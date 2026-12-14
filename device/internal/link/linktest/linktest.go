// Package linktest gives a phone session that a test drives.
package linktest

import (
	"context"
	"errors"
	"sync"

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
func (l *Link) End() { l.once.Do(func() { close(l.packets) }) }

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

// Connector gives the links that the test puts in Links.
type Connector struct{ Links chan link.Link }

func NewConnector() *Connector { return &Connector{Links: make(chan link.Link)} }

func (c *Connector) Connect(ctx context.Context) (link.Link, error) {
	select {
	case l := <-c.Links:
		return l, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}
