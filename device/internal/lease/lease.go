// Package lease controls which client may operate the phone.
package lease

import (
	"errors"
	"fmt"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
)

type EndReason int

const (
	Released EndReason = iota + 1
	IdleTimeout
	Forced
	DeviceLost
	Disconnected
)

var (
	ErrHeld  = errors.New("a different client holds the lease")
	ErrEnded = errors.New("the lease has ended")
)

type Holder struct {
	ID      uint64
	Name    string
	PID     uint32
	SinceNs int64
}

// HeldError refuses a lease because a different client holds it. It
// matches ErrHeld.
type HeldError struct {
	Holder        Holder
	IdleRemaining time.Duration
}

func (e *HeldError) Error() string {
	return fmt.Sprintf("the lease is held by %q (pid %d), idle remaining %.1fs",
		e.Holder.Name, e.Holder.PID, e.IdleRemaining.Seconds())
}

func (e *HeldError) Unwrap() error { return ErrHeld }

type Lease struct {
	holder Holder
	ended  chan EndReason
	// The fields below are guarded by Manager.mu.
	active int64
	timer  clock.Timer
	over   bool
}

func (l *Lease) Holder() Holder { return l.holder }

// Ended receives one reason when the lease ends.
func (l *Lease) Ended() <-chan EndReason { return l.ended }

// Manager gives the lease to one client at a time. A lease ends when the
// client releases it, when it is idle for the idle timeout, when an
// administrator forces it, or when the phone is lost.
type Manager struct {
	mu     sync.Mutex
	clock  clock.Clock
	idle   time.Duration
	nextID uint64
	cur    *Lease
}

func NewManager(c clock.Clock, idle time.Duration) *Manager {
	return &Manager{clock: c, idle: idle}
}

func (m *Manager) IdleTimeout() time.Duration { return m.idle }

// Acquire gives the lease, or refuses at once with a *HeldError.
func (m *Manager) Acquire(name string, pid uint32) (*Lease, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.cur != nil {
		return nil, &HeldError{Holder: m.cur.holder, IdleRemaining: m.remainLocked()}
	}
	m.nextID++
	now := m.clock.Now()
	l := &Lease{
		holder: Holder{ID: m.nextID, Name: name, PID: pid, SinceNs: now},
		ended:  make(chan EndReason, 1),
	}
	m.cur = l
	m.touchLocked(l, now)
	return l, nil
}

// Touch starts the idle time again. A gesture and a renew call touch the
// lease.
func (m *Manager) Touch(l *Lease) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if l.over {
		return ErrEnded
	}
	m.touchLocked(l, m.clock.Now())
	return nil
}

func (m *Manager) touchLocked(l *Lease, now int64) {
	l.active = now
	if l.timer != nil {
		l.timer.Stop()
	}
	l.timer = m.clock.AfterFunc(m.idle, func() { m.expire(l, now) })
}

func (m *Manager) expire(l *Lease, touched int64) {
	m.mu.Lock()
	defer m.mu.Unlock()
	// A touch after this timer was set makes the timer stale.
	if l.over || l.active != touched {
		return
	}
	m.endLocked(l, IdleTimeout)
}

// Release ends the lease l. It does nothing when l has already ended.
func (m *Manager) Release(l *Lease, reason EndReason) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.endLocked(l, reason)
}

// End ends the current lease, if there is one. It gives the holder and the
// idle time that remained.
func (m *Manager) End(reason EndReason) (Holder, time.Duration, bool) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.cur == nil {
		return Holder{}, 0, false
	}
	h, remain := m.cur.holder, m.remainLocked()
	m.endLocked(m.cur, reason)
	return h, remain, true
}

func (m *Manager) endLocked(l *Lease, reason EndReason) {
	if l.over {
		return
	}
	l.over = true
	if l.timer != nil {
		l.timer.Stop()
	}
	if m.cur == l {
		m.cur = nil
	}
	l.ended <- reason
}

// Status gives the holder and the idle time that remains.
func (m *Manager) Status() (Holder, time.Duration, bool) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.cur == nil {
		return Holder{}, 0, false
	}
	return m.cur.holder, m.remainLocked(), true
}

func (m *Manager) remainLocked() time.Duration {
	return max(m.idle-time.Duration(m.clock.Now()-m.cur.active), 0)
}
