// Package phonesession maintains the long-lived phone session state and
// connection loop, implementing core.PhoneSession and core.ControlSession.
package phonesession

import (
	"context"
	"log/slog"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const (
	gestureTimeout = 30 * time.Second
	eventBuffer    = 256
)

var (
	_ core.PhoneSession   = (*Session)(nil)
	_ core.ControlSession = (*controlSession)(nil)
)

// Session holds the current phone link and exclusive control ownership.
// A single Session lives for the lifetime of the service; reconnecting swaps
// its internal link without changing the reference held by core.Device.
type Session struct {
	clock  clock.Clock
	log    *slog.Logger
	events chan core.PhoneEvent
	cancel context.CancelFunc
	done   chan struct{}

	mu   sync.Mutex
	link link.Link       // nil when disconnected
	cur  *controlSession // nil when no client holds control
}

func newSession(c clock.Clock, log *slog.Logger) *Session {
	return &Session{
		clock:  c,
		log:    log,
		events: make(chan core.PhoneEvent, eventBuffer),
	}
}

// New creates a Session and starts its background connection loop against
// connector. Call Close to stop the loop and close Events.
func New(connector link.Connector, c clock.Clock, log *slog.Logger) *Session {
	ps := newSession(c, log)
	ctx, cancel := context.WithCancel(context.Background())
	ps.cancel = cancel
	ps.done = make(chan struct{})
	go func() {
		defer close(ps.done)
		ps.run(ctx, connector)
	}()
	return ps
}

// Close stops the background connection loop and waits for the active link
// and Events channel to finish closing.
func (ps *Session) Close() {
	if ps.cancel == nil {
		return
	}
	ps.cancel()
	<-ps.done
}

func (ps *Session) Events() <-chan core.PhoneEvent { return ps.events }

func (ps *Session) setLink(l link.Link) {
	ps.mu.Lock()
	ps.link = l
	ps.mu.Unlock()
}

func (ps *Session) clearLink(l link.Link) {
	ps.mu.Lock()
	if ps.link == l {
		ps.link = nil
	}
	var prev *controlSession
	if ps.cur != nil && ps.cur.link == l {
		prev = ps.cur
		ps.cur = nil
	}
	ps.mu.Unlock()

	if prev != nil {
		prev.end(core.EndDeviceLost, ps.log)
	}
}

func (ps *Session) Acquire(client string, pid uint32) (core.ControlSession, error) {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.link == nil {
		return nil, core.ErrPhoneNotConnected
	}
	if ps.cur != nil {
		return nil, &core.HeldError{Holder: ps.cur.holder}
	}
	cs := &controlSession{
		ps:     ps,
		link:   ps.link,
		holder: core.Holder{Name: client, PID: pid, SinceNs: ps.clock.Now()},
		done:   make(chan struct{}),
	}
	ps.cur = cs
	return cs, nil
}

func (ps *Session) Status() (width, height uint32, holder *core.Holder, connected bool) {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.link == nil {
		return 0, 0, nil, false
	}
	w, ht := ps.link.Size()
	if ps.cur != nil {
		h := ps.cur.holder
		holder = &h
	}
	return w, ht, holder, true
}

func (ps *Session) ForceRelease() (core.Holder, bool) {
	ps.mu.Lock()
	if ps.link == nil || ps.cur == nil {
		ps.mu.Unlock()
		return core.Holder{}, false
	}
	prev := ps.cur
	ps.cur = nil
	ps.mu.Unlock()

	prev.end(core.EndForced, ps.log)
	return prev.holder, true
}

func (ps *Session) check(cs *controlSession) error {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.cur != cs {
		return core.ErrLeaseEnded
	}
	return nil
}

func (ps *Session) release(cs *controlSession, reason core.EndReason) {
	ps.mu.Lock()
	released := ps.cur == cs
	if released {
		ps.cur = nil
	}
	ps.mu.Unlock()

	if released {
		cs.end(reason, ps.log)
	}
}

type controlSession struct {
	ps     *Session
	link   link.Link // bound to the link active when acquired
	holder core.Holder
	done   chan struct{}
	once   sync.Once
	reason core.EndReason // valid after done is closed
}

func (cs *controlSession) end(reason core.EndReason, log *slog.Logger) {
	cs.once.Do(func() {
		cs.reason = reason
		close(cs.done)
		log.Info("lease ended", "holder", cs.holder.Name, "pid", cs.holder.PID, "reason", reason)
	})
}

func (cs *controlSession) Done() <-chan struct{} { return cs.done }

func (cs *controlSession) Reason() core.EndReason {
	<-cs.done
	return cs.reason
}

func (cs *controlSession) Gesture(ctx context.Context, g link.Gesture) (link.Injected, error) {
	if err := cs.ps.check(cs); err != nil {
		return link.Injected{}, err
	}
	gctx, cancel := context.WithTimeout(ctx, gestureTimeout)
	defer cancel()
	return cs.link.Inject(gctx, g)
}

func (cs *controlSession) Release() core.EndReason {
	cs.ps.release(cs, core.EndReleased)
	return cs.Reason()
}

func (cs *controlSession) Close() {
	cs.ps.release(cs, core.EndDisconnected)
}
