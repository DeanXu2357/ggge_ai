// Package linktest gives a phone session that a test drives.
package linktest

import (
	"context"
	"errors"
	"sync"
	"sync/atomic"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

// ErrLost is the cause that a Link gives after End.
var ErrLost = errors.New("fake phone lost")

// Link is a phone session. Its video size is 2340x1080. Inject records the
// gesture and takes 1 µs.
type Link struct {
	clock    *clock.Fake
	packets  chan link.Packet
	mu       sync.Mutex
	gestures []link.Gesture
	closed   bool
	once     sync.Once
}

func NewLink(c *clock.Fake) *Link {
	return &Link{clock: c, packets: make(chan link.Packet)}
}

func (l *Link) Codec() string               { return "h264" }
func (l *Link) Size() (uint32, uint32)      { return 2340, 1080 }
func (l *Link) Packets() <-chan link.Packet { return l.packets }
func (l *Link) Err() error                  { return ErrLost }
func (l *Link) Close() error                { l.End(); return nil }

// End ends the session as if the phone was lost.
func (l *Link) End() {
	l.once.Do(func() {
		l.mu.Lock()
		l.closed = true
		l.mu.Unlock()
		close(l.packets)
	})
}

// Send gives one packet to the reader of Packets.
func (l *Link) Send(p link.Packet) { l.packets <- p }

func (l *Link) Inject(_ context.Context, g link.Gesture) (link.Injected, error) {
	sent := l.clock.Now()
	l.mu.Lock()
	l.gestures = append(l.gestures, g)
	l.mu.Unlock()
	return link.Injected{SentNs: sent, DoneNs: sent + 1000}, nil
}

// Gestures gives the gestures that Inject received.
func (l *Link) Gestures() []link.Gesture {
	l.mu.Lock()
	defer l.mu.Unlock()
	return append([]link.Gesture(nil), l.gestures...)
}

// Closed is true after Close or End.
func (l *Link) Closed() bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.closed
}

// Connector gives the links that the test puts in Links, and fails a
// connect with each error that the test puts in Errs.
type Connector struct {
	Links chan link.Link
	Errs  chan error
	calls atomic.Int64
}

func NewConnector() *Connector {
	return &Connector{Links: make(chan link.Link), Errs: make(chan error)}
}

func (c *Connector) Connect(ctx context.Context) (link.Link, error) {
	c.calls.Add(1)
	select {
	case l := <-c.Links:
		return l, nil
	case err := <-c.Errs:
		return nil, err
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

// Calls gives the number of calls to Connect.
func (c *Connector) Calls() int { return int(c.calls.Load()) }
