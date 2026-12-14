package core

import (
	"context"

	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

type EndReason int

const (
	EndReleased EndReason = iota + 1
	EndForced
	EndDeviceLost
	EndDisconnected
)

func (r EndReason) String() string {
	switch r {
	case EndReleased:
		return "released"
	case EndForced:
		return "forced"
	case EndDeviceLost:
		return "device_lost"
	case EndDisconnected:
		return "disconnected"
	}
	return "unknown"
}

// PhoneEvent is one stream event from a PhoneSession. Either Packet is
// non-nil (with Codec set) or Interrupted is non-empty.
type PhoneEvent struct {
	Codec       string
	Packet      *link.Packet
	Interrupted string
}

// ControlSession is the control lease of one client, bound to the phone session
// that granted it. Callers must call Close when finished so the lease is
// released if it has not already ended.
type ControlSession interface {
	// Done is closed when the lease ends. Reason then gives the cause.
	Done() <-chan struct{}
	Reason() EndReason
	// Gesture injects g and gives the service times around the injection. It
	// returns ErrLeaseEnded when the lease has ended.
	Gesture(ctx context.Context, g link.Gesture) (link.Injected, error)
	// Release ends the lease and returns the cause of the end. The cause is not
	// EndReleased when the lease ended before.
	Release() EndReason
	// Close releases the lease with EndDisconnected if it has not already ended.
	Close()
}

// PhoneSession is the contract between core and the phone connection and
// exclusive control ownership.
type PhoneSession interface {
	Status() (width, height uint32, holder *Holder, connected bool)
	Acquire(client string, pid uint32) (ControlSession, error)
	ForceRelease() (Holder, bool)
}

// Acquire gives the lease, or refuses at once with ErrPhoneNotConnected or
// a *HeldError.
func (d *Device) Acquire(client string, pid uint32) (ControlSession, error) {
	cs, err := d.phone.Acquire(client, pid)
	if err != nil {
		return nil, err
	}
	d.log.Info("lease granted", "holder", client, "pid", pid)
	return cs, nil
}
