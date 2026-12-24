// Package core is the contract of the device service without a transport.
// A transport, such as the gRPC server, maps its messages to the calls of
// PhoneSession and ControlSession.
package core

import (
	"context"
	"errors"
	"fmt"

	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

var (
	ErrCodecNotAccepted  = errors.New("the client does not accept the codec of the stream")
	ErrControlHeld       = errors.New("a different client holds the control session")
	ErrControlEnded      = errors.New("the control session has ended")
	ErrPhoneNotConnected = errors.New("the phone is not connected")
	ErrStopped           = errors.New("the service stops")
)

// PhoneSession owns the phone. It connects to the phone only while a
// control session is open.
type PhoneSession interface {
	Status() Status
	// Open gives the control session to client, or refuses at once with
	// ErrCodecNotAccepted, a *HeldError, or ErrStopped. accept lists the
	// codecs that the client can decode; an empty list accepts each codec.
	Open(client string, pid uint32, accept []string) (ControlSession, error)
	// ForceRelease ends the current control session. ok is false when no
	// control session is open.
	ForceRelease(reason string) (previous Holder, ok bool)
}

// ControlSession is the hold of one client on the phone: it reads the
// stream and sends gestures. Callers must call Close when finished.
type ControlSession interface {
	// Events gives the stream from the first config packet of each phone
	// session. It is closed when the control session ends.
	Events() <-chan Event
	// Gesture waits for the phone, injects g and gives the service times
	// around the injection. It returns ErrControlEnded when the control
	// session has ended, and ErrPhoneNotConnected when no phone session
	// comes in time.
	Gesture(ctx context.Context, g link.Gesture) (link.Injected, error)
	// Done is closed when the control session ends. Reason then gives the
	// cause.
	Done() <-chan struct{}
	Reason() EndReason
	// Release ends the control session and returns the cause of the end.
	// The cause is not EndReleased when the control session ended before.
	Release() EndReason
	// Close ends the control session with EndDisconnected if it has not
	// already ended.
	Close()
}

type PhoneState int

const (
	PhoneIdle PhoneState = iota + 1
	PhoneConnecting
	PhoneConnected
	PhoneRetrying
)

func (s PhoneState) String() string {
	switch s {
	case PhoneIdle:
		return "idle"
	case PhoneConnecting:
		return "connecting"
	case PhoneConnected:
		return "connected"
	case PhoneRetrying:
		return "retrying"
	}
	return "unknown"
}

type Status struct {
	Serial        string
	State         PhoneState
	Width, Height uint32 // 0 when the phone is not connected
	Codec         string
	BitRate       uint32
	MaxSize       uint32
	Holder        *Holder // nil when no control session is open
	Offset        Offset
}

// Holder identifies the client of a control session.
type Holder struct {
	Name    string
	PID     uint32
	SinceNs int64
}

// HeldError refuses Open because a different client holds the control
// session. It matches ErrControlHeld.
type HeldError struct {
	Holder Holder
}

func (e *HeldError) Error() string {
	return fmt.Sprintf("the control session is held by %q (pid %d)", e.Holder.Name, e.Holder.PID)
}

func (e *HeldError) Unwrap() error { return ErrControlHeld }

type EndReason int

const (
	EndReleased EndReason = iota + 1
	EndForced
	EndDisconnected
	EndOverflow
	EndStopped
)

func (r EndReason) String() string {
	switch r {
	case EndReleased:
		return "released"
	case EndForced:
		return "forced"
	case EndDisconnected:
		return "disconnected"
	case EndOverflow:
		return "overflow"
	case EndStopped:
		return "stopped"
	}
	return "unknown"
}

// Frame is one packet with its frame number and times.
type Frame struct {
	N               uint64
	Codec           string
	Packet          link.Packet
	DeviceCaptureNs int64 // 0 for a config packet
	HostCaptureNs   int64 // derived with the offset; 0 for a config packet
}

// Offset is the clock offset estimate: device time = host time + OffsetNs.
type Offset struct {
	OffsetNs  int64
	WindowNs  int64
	UpdatedNs int64
}

// Event is one stream event. Either Frame is non-nil or Interrupted gives
// the cause of the end of a phone session.
type Event struct {
	Frame       *Frame
	Interrupted string
}
