// Package core is the device service without a transport. It owns the
// phone session, gives the control lease to one client at a time, and sends
// the stream to each subscriber. A transport, such as the gRPC server, maps
// its messages to the calls of Device.
package core

import (
	"errors"
	"log/slog"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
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
	IdleTimeout  time.Duration
	// SubscriberBuffer is the number of packets that a subscriber can fall
	// behind before the service drops it.
	SubscriberBuffer int
}

var (
	ErrPhoneNotConnected = errors.New("the phone is not connected")
	ErrCodecNotAccepted  = errors.New("the client does not accept the codec of the stream")
)

// HeldError refuses Acquire because a different client holds the lease.
type HeldError = lease.HeldError

type Device struct {
	cfg       Config
	clock     clock.Clock
	connector link.Connector
	hub       *stream.Hub
	leases    *lease.Manager
	log       *slog.Logger

	// mu guards link. Acquire and the end of a phone session hold it, so a
	// lease is never given after the phone is lost.
	mu   sync.Mutex
	link link.Link
}

func New(cfg Config, c clock.Clock, connector link.Connector, log *slog.Logger) *Device {
	return &Device{
		cfg:       cfg,
		clock:     c,
		connector: connector,
		hub:       stream.NewHub(cfg.OffsetWindow, cfg.SubscriberBuffer),
		leases:    lease.NewManager(c, cfg.IdleTimeout),
		log:       log,
	}
}

func (d *Device) currentLink() link.Link {
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.link
}

// HolderStatus is a lease holder and the idle time that remains.
type HolderStatus struct {
	lease.Holder
	IdleRemaining time.Duration
}

type Status struct {
	Serial        string
	Connected     bool
	Width, Height uint32 // 0 when the phone is not connected
	Codec         string
	BitRate       uint32
	MaxSize       uint32
	IdleTimeout   time.Duration
	Holder        *HolderStatus // nil when no client holds the lease
	RecordDir     string
	Offset        stream.Offset
}

func (d *Device) Status() Status {
	st := Status{
		Serial:      d.cfg.Serial,
		Codec:       d.cfg.Codec,
		BitRate:     d.cfg.BitRate,
		MaxSize:     d.cfg.MaxSize,
		IdleTimeout: d.cfg.IdleTimeout,
		RecordDir:   d.cfg.RecordDir,
		Offset:      d.hub.Offset(),
	}
	if l := d.currentLink(); l != nil {
		st.Connected = true
		st.Width, st.Height = l.Size()
	}
	if h, remain, ok := d.leases.Status(); ok {
		st.Holder = &HolderStatus{Holder: h, IdleRemaining: remain}
	}
	return st
}

// ForceRelease ends the lease of the current holder. ok is false when no
// client holds the lease.
func (d *Device) ForceRelease(reason string) (previous HolderStatus, ok bool) {
	h, remain, ok := d.leases.End(lease.Forced)
	if !ok {
		return HolderStatus{}, false
	}
	d.log.Info("lease forced", "holder", h.Name, "pid", h.PID, "reason", reason)
	return HolderStatus{Holder: h, IdleRemaining: remain}, true
}
