package service

import (
	"context"
	"errors"
	"sync"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

// fakeLink is a phone session that the test drives.
type fakeLink struct {
	clock    *clock.Fake
	packets  chan link.Packet
	mu       sync.Mutex
	gestures []link.Gesture
	once     sync.Once
}

func newFakeLink(c *clock.Fake) *fakeLink {
	return &fakeLink{clock: c, packets: make(chan link.Packet)}
}

func (l *fakeLink) Codec() string               { return "h264" }
func (l *fakeLink) Size() (uint32, uint32)      { return 0, 0 }
func (l *fakeLink) Packets() <-chan link.Packet { return l.packets }
func (l *fakeLink) Err() error                  { return errors.New("fake phone lost") }
func (l *fakeLink) Close() error                { l.end(); return nil }
func (l *fakeLink) end()                        { l.once.Do(func() { close(l.packets) }) }
func (l *fakeLink) send(p link.Packet)          { l.packets <- p }

func (l *fakeLink) Inject(_ context.Context, g link.Gesture) (link.Injected, error) {
	sent := l.clock.Now()
	l.mu.Lock()
	l.gestures = append(l.gestures, g)
	l.mu.Unlock()
	return link.Injected{SentNs: sent, DoneNs: sent + 1000}, nil
}

func (l *fakeLink) sentGestures() []link.Gesture {
	l.mu.Lock()
	defer l.mu.Unlock()
	return append([]link.Gesture(nil), l.gestures...)
}

// fakeConnector gives the links that the test puts in it.
type fakeConnector struct{ links chan link.Link }

func (c *fakeConnector) Connect(ctx context.Context) (link.Link, error) {
	select {
	case l := <-c.links:
		return l, nil
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}
