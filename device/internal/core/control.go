package core

import (
	"context"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const gestureTimeout = 30 * time.Second

// ControlSession is the control lease of one client. It lives until the
// lease ends or the context of Acquire ends; the end of the context
// releases the lease.
type ControlSession struct {
	d      *Device
	lease  *lease.Lease
	done   chan struct{}
	reason lease.EndReason // valid after done is closed
}

// Acquire gives the lease, or refuses at once with ErrPhoneNotConnected or
// a *HeldError.
func (d *Device) Acquire(ctx context.Context, client string, pid uint32) (*ControlSession, error) {
	d.mu.Lock()
	if d.link == nil {
		d.mu.Unlock()
		return nil, ErrPhoneNotConnected
	}
	l, err := d.leases.Acquire(client, pid)
	d.mu.Unlock()
	if err != nil {
		return nil, err
	}
	d.log.Info("lease granted", "holder", client, "pid", pid)
	cs := &ControlSession{d: d, lease: l, done: make(chan struct{})}
	go cs.watch(ctx)
	return cs, nil
}

func (cs *ControlSession) watch(ctx context.Context) {
	var reason lease.EndReason
	select {
	case reason = <-cs.lease.Ended():
	case <-ctx.Done():
		cs.d.leases.Release(cs.lease, lease.Disconnected)
		reason = <-cs.lease.Ended()
	}
	h := cs.lease.Holder()
	cs.d.log.Info("lease ended", "holder", h.Name, "pid", h.PID, "reason", reason)
	cs.reason = reason
	close(cs.done)
}

// Done is closed when the lease ends. Reason then gives the cause.
func (cs *ControlSession) Done() <-chan struct{} { return cs.done }

func (cs *ControlSession) Reason() lease.EndReason {
	<-cs.done
	return cs.reason
}

func (cs *ControlSession) IdleTimeout() time.Duration { return cs.d.leases.IdleTimeout() }

// Gesture injects g and gives the service times around the injection. It
// gives lease.ErrEnded when the lease has ended.
func (cs *ControlSession) Gesture(ctx context.Context, g link.Gesture) (link.Injected, error) {
	if err := cs.d.leases.Touch(cs.lease); err != nil {
		return link.Injected{}, err
	}
	l := cs.d.currentLink()
	if l == nil {
		return link.Injected{}, ErrPhoneNotConnected
	}
	gctx, cancel := context.WithTimeout(ctx, gestureTimeout)
	defer cancel()
	inj, err := l.Inject(gctx, g)
	// The idle time starts after the gesture, also after a long swipe.
	_ = cs.d.leases.Touch(cs.lease)
	return inj, err
}

// Renew starts the idle time again and gives the idle time that remains.
func (cs *ControlSession) Renew() (time.Duration, error) {
	if err := cs.d.leases.Touch(cs.lease); err != nil {
		return 0, err
	}
	return cs.d.leases.IdleTimeout(), nil
}

// Release ends the lease and gives the cause of the end. The cause is not
// Released when the lease ended before.
func (cs *ControlSession) Release() lease.EndReason {
	cs.d.leases.Release(cs.lease, lease.Released)
	return cs.Reason()
}
