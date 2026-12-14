// Package stream numbers the packets from the phone and sends them to each
// subscriber.
package stream

import (
	"log/slog"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

var (
	_ core.StreamHub    = (*Hub)(nil)
	_ core.Subscription = (*subscription)(nil)
)

// A GOP longer than this clears the replay cache to bound memory.
const maxCachedPackets = 4096

type Hub struct {
	mu        sync.Mutex
	next      uint64
	nextSubID uint64
	config    *core.Frame
	gop       []core.Frame
	subs      map[uint64]*subscription
	estimator offsetEstimator
	offset    core.Offset
	bufSize   int
	closed    bool
	log       *slog.Logger
}

// NewHub creates a Hub that consumes src, numbers frames, estimates clock
// offset, caches the active replay GOP, and fans events out to subscribers.
// When src closes, Hub closes all active subscriptions cleanly.
func NewHub(src <-chan core.PhoneEvent, offsetWindow time.Duration, subscriberBuffer int, log *slog.Logger) *Hub {
	h := &Hub{
		next:      1,
		subs:      map[uint64]*subscription{},
		estimator: offsetEstimator{window: int64(offsetWindow)},
		offset:    core.Offset{WindowNs: int64(offsetWindow)},
		bufSize:   subscriberBuffer,
		log:       log,
	}
	if src != nil {
		go h.run(src)
	}
	return h
}

func (h *Hub) run(src <-chan core.PhoneEvent) {
	defer h.close()
	for ev := range src {
		if ev.Packet != nil {
			h.publish(ev.Codec, *ev.Packet)
		} else {
			h.interrupt(ev.Interrupted)
		}
	}
}

type subscription struct {
	id     uint64
	hub    *Hub
	events chan core.Event
	done   chan struct{}
	err    error // valid after done or events is closed
}

func (s *subscription) ID() uint64                 { return s.id }
func (s *subscription) Events() <-chan core.Event  { return s.events }
func (s *subscription) Done() <-chan struct{}      { return s.done }
func (s *subscription) Err() error                 { return s.err }
func (s *subscription) Close()                     { s.hub.unsubscribe(s.id) }

// Subscribe adds a subscriber. Its channel first holds the cached config
// packet and the packets since the last keyframe marked as replay, followed by
// live events.
func (h *Hub) Subscribe() core.Subscription {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.nextSubID++
	id := h.nextSubID
	if h.closed {
		ch := make(chan core.Event)
		close(ch)
		done := make(chan struct{})
		close(done)
		return &subscription{id: id, hub: h, events: ch, done: done}
	}
	replay := h.replayLocked()
	ch := make(chan core.Event, len(replay)+h.bufSize)
	for i := range replay {
		f := replay[i]
		ch <- core.Event{Frame: &f}
	}
	s := &subscription{
		id:     id,
		hub:    h,
		events: ch,
		done:   make(chan struct{}),
	}
	h.subs[id] = s
	return s
}

func (h *Hub) unsubscribe(id uint64) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.removeLocked(id, nil)
}

func (h *Hub) removeLocked(id uint64, err error) {
	s, ok := h.subs[id]
	if !ok {
		return
	}
	delete(h.subs, id)
	s.err = err
	close(s.done)
	close(s.events)
}

// ReplayLen returns the number of packets in the replay cache.
func (h *Hub) ReplayLen() int {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.config == nil {
		return 0
	}
	return len(h.gop) + 1
}

func (h *Hub) replayLocked() []core.Frame {
	if h.config == nil {
		return nil
	}
	out := make([]core.Frame, 0, len(h.gop)+1)
	out = append(out, *h.config)
	out = append(out, h.gop...)
	for i := range out {
		out[i].Replay = true
	}
	return out
}

func (h *Hub) Offset() core.Offset {
	h.mu.Lock()
	defer h.mu.Unlock()
	return h.offset
}

func (h *Hub) publish(codec string, p link.Packet) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.closed {
		return
	}
	f := core.Frame{N: h.next, Codec: codec, Packet: p}
	h.next++
	if !p.Config {
		f.DeviceCaptureNs = p.PTSMicros * 1000
		est := h.estimator.add(p.ReceiveNs, f.DeviceCaptureNs-p.ReceiveNs)
		if diff := est - h.offset.OffsetNs; h.offset.UpdatedNs == 0 || diff > int64(time.Millisecond) || diff < -int64(time.Millisecond) {
			h.offset.OffsetNs = est
			h.offset.UpdatedNs = p.ReceiveNs
		}
		f.HostCaptureNs = f.DeviceCaptureNs - h.offset.OffsetNs
	}
	switch {
	case p.Config:
		c := f
		h.config = &c
		h.gop = nil
	case p.Key:
		h.gop = append(h.gop[:0:0], f)
	case len(h.gop) > 0 && len(h.gop) < maxCachedPackets:
		h.gop = append(h.gop, f)
	default:
		if len(h.gop) > 0 {
			if h.log != nil {
				h.log.Warn("GOP exceeded replay cache limit; cleared replay cache until next keyframe",
					"packets", len(h.gop), "limit", maxCachedPackets, "frame", f.N)
			}
			h.gop = nil
		}
	}
	h.sendLocked(core.Event{Frame: &f})
}

func (h *Hub) interrupt(reason string) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.closed {
		return
	}
	h.config = nil
	h.gop = nil
	h.estimator.reset()
	h.offset.UpdatedNs = 0
	h.sendLocked(core.Event{Interrupted: reason})
}

func (h *Hub) close() {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.closed {
		return
	}
	h.closed = true
	h.config = nil
	h.gop = nil
	for id := range h.subs {
		h.removeLocked(id, nil)
	}
}

func (h *Hub) sendLocked(ev core.Event) {
	for id, s := range h.subs {
		select {
		case s.events <- ev:
		default:
			h.removeLocked(id, core.ErrOverflow)
		}
	}
}
