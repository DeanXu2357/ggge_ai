// Package core is the device service without a transport. It coordinates
// the phone session contract, gives the control lease to one client at a time,
// and sends the stream to each subscriber. A transport, such as the gRPC
// server, maps its messages to the calls of Device.
package core

import (
	"errors"
	"fmt"
	"log/slog"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

type Config struct {
	Serial       string
	Codec        string // h264 or h265
	BitRate      uint32
	MaxSize      uint32
	RecordDir    string
	RecordName   string // template; see record.Name
	OffsetWindow time.Duration
	// SubscriberBuffer is the number of packets that a subscriber can fall
	// behind before the service drops it.
	SubscriberBuffer int
}

var (
	ErrPhoneNotConnected = errors.New("the phone is not connected")
	ErrCodecNotAccepted  = errors.New("the client does not accept the codec of the stream")
	ErrLeaseHeld         = errors.New("a different client holds the lease")
	ErrLeaseEnded        = errors.New("the lease has ended")
)

// Holder identifies the client that currently holds or previously held the lease.
type Holder struct {
	Name    string
	PID     uint32
	SinceNs int64
}

// HeldError refuses Acquire because a different client holds the lease. It
// matches ErrLeaseHeld.
type HeldError struct {
	Holder Holder
}

func (e *HeldError) Error() string {
	return fmt.Sprintf("the lease is held by %q (pid %d)", e.Holder.Name, e.Holder.PID)
}

func (e *HeldError) Unwrap() error { return ErrLeaseHeld }

type Device struct {
	cfg   Config
	clock clock.Clock
	phone PhoneSession
	hub   *stream.Hub
	log   *slog.Logger
}

func New(cfg Config, c clock.Clock, phone PhoneSession, log *slog.Logger) *Device {
	d := &Device{
		cfg:   cfg,
		clock: c,
		phone: phone,
		hub:   stream.NewHub(cfg.OffsetWindow, cfg.SubscriberBuffer),
		log:   log,
	}
	if evs := phone.Events(); evs != nil {
		go d.pipe(evs)
	}
	return d
}

func (d *Device) pipe(evs <-chan PhoneEvent) {
	defer d.hub.Close()
	for ev := range evs {
		if ev.Packet != nil {
			d.hub.Publish(ev.Codec, *ev.Packet)
		} else {
			d.hub.Interrupt(ev.Interrupted)
		}
	}
}

type Status struct {
	Serial        string
	Connected     bool
	Width, Height uint32 // 0 when the phone is not connected
	Codec         string
	BitRate       uint32
	MaxSize       uint32
	Holder        *Holder // nil when no client holds the lease
	RecordDir     string
	Offset        stream.Offset
}

func (d *Device) Status() Status {
	st := Status{
		Serial:    d.cfg.Serial,
		Codec:     d.cfg.Codec,
		BitRate:   d.cfg.BitRate,
		MaxSize:   d.cfg.MaxSize,
		RecordDir: d.cfg.RecordDir,
		Offset:    d.hub.Offset(),
	}
	st.Width, st.Height, st.Holder, st.Connected = d.phone.Status()
	return st
}

// ForceRelease ends the lease of the current holder. ok is false when no
// client holds the lease.
func (d *Device) ForceRelease(reason string) (previous Holder, ok bool) {
	prev, ok := d.phone.ForceRelease()
	if !ok {
		return Holder{}, false
	}
	d.log.Info("lease forced", "holder", prev.Name, "pid", prev.PID, "reason", reason)
	return prev, true
}
