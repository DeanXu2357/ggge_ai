// Package stream numbers the packets from the phone and sends them to each
// subscriber.
package stream

import (
	"errors"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

// Frame is one packet with its frame number and times.
type Frame struct {
	N               uint64
	Codec           string
	Packet          link.Packet
	DeviceCaptureNs int64 // 0 for a config packet
	HostCaptureNs   int64 // derived with the offset; 0 for a config packet
	Replay          bool
}

// Offset is the clock offset estimate: device time = host time + OffsetNs.
type Offset struct {
	OffsetNs  int64 `json:"offset_ns"`
	WindowNs  int64 `json:"window_ns"`
	UpdatedNs int64 `json:"updated_host_ns"`
}

// Item is what a subscriber reads: a frame, an offset change, or the end
// of a phone session.
type Item struct {
	Frame       *Frame
	Offset      *Offset
	Interrupted string
}

var ErrOverflow = errors.New("the subscriber did not read fast enough")

// A GOP longer than this stops the cache. The phone sends a keyframe about
// each 10 s; at 30 frames each second a GOP has about 300 packets.
const maxCachedPackets = 4096

type Hub struct {
	mu        sync.Mutex
	next      uint64
	config    *Frame
	gop       []Frame
	subs      map[*Sub]struct{}
	estimator offsetEstimator
	offset    Offset
	bufSize   int
	closed    bool
}

func NewHub(offsetWindow time.Duration, subscriberBuffer int) *Hub {
	return &Hub{
		next:      1,
		subs:      map[*Sub]struct{}{},
		estimator: offsetEstimator{window: int64(offsetWindow)},
		offset:    Offset{WindowNs: int64(offsetWindow)},
		bufSize:   subscriberBuffer,
	}
}

type Sub struct {
	hub   *Hub
	items chan Item
	done  chan struct{}
	err   error
	once  sync.Once
}

func (s *Sub) Items() <-chan Item { return s.items }

// Done is closed when the hub drops the subscriber. Err gives the cause.
func (s *Sub) Done() <-chan struct{} { return s.done }
func (s *Sub) Err() error            { return s.err }

func (s *Sub) Close() {
	s.hub.mu.Lock()
	delete(s.hub.subs, s)
	s.hub.mu.Unlock()
}

func (s *Sub) drop(err error) {
	s.once.Do(func() {
		s.err = err
		close(s.done)
	})
}

// Subscribe adds a subscriber. It returns the cached config packet and the
// packets since the last keyframe, marked as replay; the live packets come
// on Items after them.
func (h *Hub) Subscribe() (*Sub, []Frame) {
	h.mu.Lock()
	defer h.mu.Unlock()
	s := &Sub{hub: h, items: make(chan Item, h.bufSize), done: make(chan struct{})}
	if h.closed {
		s.drop(nil)
		return s, nil
	}
	h.subs[s] = struct{}{}
	return s, h.replayLocked()
}

// Cached returns the config packet and the packets since the last keyframe,
// and the number of the newest packet.
func (h *Hub) Cached() ([]Frame, uint64) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.config == nil || len(h.gop) == 0 {
		return nil, h.next - 1
	}
	return h.framesLocked(false), h.next - 1
}

func (h *Hub) replayLocked() []Frame {
	if h.config == nil {
		return nil
	}
	return h.framesLocked(true)
}

func (h *Hub) framesLocked(replay bool) []Frame {
	out := make([]Frame, 0, len(h.gop)+1)
	out = append(out, *h.config)
	out = append(out, h.gop...)
	if replay {
		for i := range out {
			out[i].Replay = true
		}
	}
	return out
}

func (h *Hub) Offset() Offset {
	h.mu.Lock()
	defer h.mu.Unlock()
	return h.offset
}

// Publish numbers one packet and sends it to each subscriber. A subscriber
// whose buffer is full is dropped: a decoder cannot skip packets.
func (h *Hub) Publish(codec string, p link.Packet) Frame {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.closed {
		return Frame{}
	}
	f := Frame{N: h.next, Codec: codec, Packet: p}
	h.next++
	var changed *Offset
	if !p.Config {
		f.DeviceCaptureNs = p.PTSMicros * 1000
		est := h.estimator.add(p.ReceiveNs, f.DeviceCaptureNs-p.ReceiveNs)
		if diff := est - h.offset.OffsetNs; h.offset.UpdatedNs == 0 || diff > int64(time.Millisecond) || diff < -int64(time.Millisecond) {
			h.offset.OffsetNs = est
			h.offset.UpdatedNs = p.ReceiveNs
			o := h.offset
			changed = &o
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
		h.gop = nil
	}
	if changed != nil {
		h.sendLocked(Item{Offset: changed})
	}
	h.sendLocked(Item{Frame: &f})
	return f
}

// Interrupt ends the phone session for each subscriber and clears the
// cache. Frame numbers continue.
func (h *Hub) Interrupt(reason string) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.closed {
		return
	}
	h.config = nil
	h.gop = nil
	h.estimator.reset()
	h.offset.UpdatedNs = 0
	h.sendLocked(Item{Interrupted: reason})
}

// Close ends the hub and closes all subscribers cleanly.
func (h *Hub) Close() {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.closed {
		return
	}
	h.closed = true
	h.config = nil
	h.gop = nil
	for s := range h.subs {
		delete(h.subs, s)
		s.drop(nil)
	}
}

func (h *Hub) sendLocked(it Item) {
	for s := range h.subs {
		select {
		case s.items <- it:
		default:
			delete(h.subs, s)
			s.drop(ErrOverflow)
		}
	}
}
