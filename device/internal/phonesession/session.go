// Package phonesession owns the phone. It implements core.PhoneSession and
// core.ControlSession: it connects to the phone only while a control session
// is open, and it numbers the packets and sends them to that control session.
package phonesession

import (
	"context"
	"fmt"
	"log/slog"
	"slices"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const gestureTimeout = 30 * time.Second

var (
	_ core.PhoneSession   = (*Session)(nil)
	_ core.ControlSession = (*controlSession)(nil)
)

type Config struct {
	Serial       string
	Codec        string // h264 or h265
	BitRate      uint32
	MaxSize      uint32
	OffsetWindow time.Duration
	// Buffer is the number of events that a control session can fall
	// behind before it ends with core.EndOverflow.
	Buffer int
}

// Session lives for the lifetime of the service. Each control session gets
// its own phone sessions: the first one starts after Open, and the last one
// ends with the control session. Thus each control session reads the stream
// from a config packet and a keyframe.
type Session struct {
	cfg    Config
	clock  clock.Clock
	log    *slog.Logger
	wake   chan struct{}
	cancel context.CancelFunc
	done   chan struct{}

	mu        sync.Mutex
	state     core.PhoneState
	cur       *controlSession // nil when no control session is open
	link      link.Link       // nil when no phone session runs for cur
	linkOwner *controlSession
	linkUp    chan struct{} // closed when link is set
	stopped   bool
	next      uint64
	estimator offsetEstimator
	offset    core.Offset
}

// New creates a Session and starts its connection loop against connector.
// Call Close to stop the loop.
func New(connector link.Connector, cfg Config, c clock.Clock, log *slog.Logger) *Session {
	ctx, cancel := context.WithCancel(context.Background())
	ps := &Session{
		cfg:       cfg,
		clock:     c,
		log:       log,
		wake:      make(chan struct{}, 1),
		cancel:    cancel,
		done:      make(chan struct{}),
		state:     core.PhoneIdle,
		linkUp:    make(chan struct{}),
		next:      1,
		estimator: offsetEstimator{window: int64(cfg.OffsetWindow)},
		offset:    core.Offset{WindowNs: int64(cfg.OffsetWindow)},
	}
	go func() {
		defer close(ps.done)
		ps.run(ctx, connector)
	}()
	return ps
}

// Close ends the open control session with core.EndStopped, stops the
// connection loop, and waits until the phone session is closed.
func (ps *Session) Close() {
	ps.mu.Lock()
	ps.stopped = true
	if ps.cur != nil {
		ps.endLocked(ps.cur, core.EndStopped)
	}
	ps.mu.Unlock()
	ps.cancel()
	<-ps.done
}

func (ps *Session) Status() core.Status {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	st := core.Status{
		Serial:  ps.cfg.Serial,
		State:   ps.state,
		Codec:   ps.cfg.Codec,
		BitRate: ps.cfg.BitRate,
		MaxSize: ps.cfg.MaxSize,
		Offset:  ps.offset,
	}
	if ps.cur == nil {
		st.State = core.PhoneIdle
	} else {
		h := ps.cur.holder
		st.Holder = &h
	}
	if ps.link != nil {
		st.Width, st.Height = ps.link.Size()
	}
	return st
}

func (ps *Session) Open(client string, pid uint32, accept []string) (core.ControlSession, error) {
	if len(accept) > 0 && !slices.Contains(accept, ps.cfg.Codec) {
		return nil, core.ErrCodecNotAccepted
	}
	ps.mu.Lock()
	if ps.stopped {
		ps.mu.Unlock()
		return nil, core.ErrStopped
	}
	if ps.cur != nil {
		h := ps.cur.holder
		ps.mu.Unlock()
		return nil, &core.HeldError{Holder: h}
	}
	ctx, cancel := context.WithCancel(context.Background())
	cs := &controlSession{
		ps:     ps,
		holder: core.Holder{Name: client, PID: pid, SinceNs: ps.clock.Now()},
		events: make(chan core.Event, ps.cfg.Buffer),
		done:   make(chan struct{}),
		ctx:    ctx,
		cancel: cancel,
	}
	ps.cur = cs
	ps.state = core.PhoneConnecting
	ps.mu.Unlock()

	select {
	case ps.wake <- struct{}{}:
	default:
	}
	ps.log.Info("control session opened", "holder", client, "pid", pid)
	return cs, nil
}

func (ps *Session) ForceRelease(reason string) (core.Holder, bool) {
	ps.mu.Lock()
	cs := ps.cur
	ended := cs != nil && ps.endLocked(cs, core.EndForced)
	ps.mu.Unlock()
	if !ended {
		return core.Holder{}, false
	}
	ps.log.Info("control session forced", "holder", cs.holder.Name, "pid", cs.holder.PID, "reason", reason)
	return cs.holder, true
}

// endLocked ends cs if it is the open control session. It closes the
// events of cs under ps.mu, so that sendLocked never sends on a closed
// channel.
func (ps *Session) endLocked(cs *controlSession, reason core.EndReason) bool {
	if ps.cur != cs {
		return false
	}
	ps.cur = nil
	if ps.linkOwner == cs {
		ps.link, ps.linkOwner = nil, nil
	}
	cs.reason = reason
	close(cs.events)
	close(cs.done)
	cs.cancel()
	ps.log.Info("control session ended", "holder", cs.holder.Name, "pid", cs.holder.PID, "reason", reason)
	return true
}

func (ps *Session) end(cs *controlSession, reason core.EndReason) {
	ps.mu.Lock()
	ps.endLocked(cs, reason)
	ps.mu.Unlock()
}

func (ps *Session) setState(cs *controlSession, s core.PhoneState) {
	ps.mu.Lock()
	if ps.cur == cs {
		ps.state = s
	}
	ps.mu.Unlock()
}

// setLink is false when cs has ended.
func (ps *Session) setLink(cs *controlSession, l link.Link) bool {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.cur != cs {
		return false
	}
	ps.link, ps.linkOwner = l, cs
	ps.state = core.PhoneConnected
	close(ps.linkUp)
	ps.linkUp = make(chan struct{})
	return true
}

func (ps *Session) clearLink(l link.Link) {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.link == l {
		ps.link, ps.linkOwner = nil, nil
	}
	ps.estimator.reset()
	ps.offset.UpdatedNs = 0
}

// waitLink gives the phone session of cs when it comes.
func (ps *Session) waitLink(ctx context.Context, cs *controlSession) (link.Link, error) {
	for {
		ps.mu.Lock()
		l, up := ps.link, ps.linkUp
		if ps.linkOwner != cs {
			l = nil
		}
		ps.mu.Unlock()
		if l != nil {
			return l, nil
		}
		select {
		case <-up:
		case <-cs.done:
			return nil, core.ErrControlEnded
		case <-ctx.Done():
			return nil, fmt.Errorf("%w: %w", core.ErrPhoneNotConnected, ctx.Err())
		}
	}
}

// publish numbers p, derives its host capture time, and sends it to cs. It
// is false when cs has ended.
func (ps *Session) publish(cs *controlSession, codec string, p link.Packet) bool {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.cur != cs {
		return false
	}
	f := core.Frame{N: ps.next, Codec: codec, Packet: p}
	ps.next++
	if !p.Config {
		f.DeviceCaptureNs = p.PTSMicros * 1000
		est := ps.estimator.add(p.ReceiveNs, f.DeviceCaptureNs-p.ReceiveNs)
		if diff := est - ps.offset.OffsetNs; ps.offset.UpdatedNs == 0 || diff > int64(time.Millisecond) || diff < -int64(time.Millisecond) {
			ps.offset.OffsetNs = est
			ps.offset.UpdatedNs = p.ReceiveNs
		}
		f.HostCaptureNs = f.DeviceCaptureNs - ps.offset.OffsetNs
	}
	return ps.sendLocked(cs, core.Event{Frame: &f})
}

func (ps *Session) interrupt(cs *controlSession, reason string) {
	ps.mu.Lock()
	defer ps.mu.Unlock()
	if ps.cur == cs {
		ps.sendLocked(cs, core.Event{Interrupted: reason})
	}
}

// sendLocked ends cs with core.EndOverflow when its buffer is full. A
// control session that skips packets cannot decode the stream until the
// next keyframe, and the service keeps no keyframe to send it.
func (ps *Session) sendLocked(cs *controlSession, ev core.Event) bool {
	select {
	case cs.events <- ev:
		return true
	default:
		ps.endLocked(cs, core.EndOverflow)
		return false
	}
}

type controlSession struct {
	ps     *Session
	holder core.Holder
	events chan core.Event
	done   chan struct{}
	reason core.EndReason // valid after done is closed
	// ctx ends with the control session. It stops the phone session of
	// the control session.
	ctx    context.Context
	cancel context.CancelFunc
}

func (cs *controlSession) Events() <-chan core.Event { return cs.events }
func (cs *controlSession) Done() <-chan struct{}     { return cs.done }

func (cs *controlSession) Reason() core.EndReason {
	<-cs.done
	return cs.reason
}

func (cs *controlSession) Gesture(ctx context.Context, g link.Gesture) (link.Injected, error) {
	if cs.ended() {
		return link.Injected{}, core.ErrControlEnded
	}
	gctx, cancel := context.WithTimeout(ctx, gestureTimeout)
	defer cancel()
	l, err := cs.ps.waitLink(gctx, cs)
	if err != nil {
		return link.Injected{}, err
	}
	if cs.ended() {
		return link.Injected{}, core.ErrControlEnded
	}
	return l.Inject(gctx, g)
}

func (cs *controlSession) ended() bool {
	select {
	case <-cs.done:
		return true
	default:
		return false
	}
}

func (cs *controlSession) Release() core.EndReason {
	cs.ps.end(cs, core.EndReleased)
	return cs.Reason()
}

func (cs *controlSession) Close() { cs.ps.end(cs, core.EndDisconnected) }
