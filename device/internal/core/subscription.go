package core

import (
	"slices"
	"sync"

	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

// Event is one event of a subscription. Either Frame is non-nil, or
// Interrupted is set when the phone session ended.
type Event struct {
	Frame *stream.Frame
	// Interrupted is the cause when the phone session ended. The next
	// session starts with a new config packet.
	Interrupted string
}

// Subscription sends each packet of the stream to one client, first the
// cached packets as replay, then the live packets.
type Subscription struct {
	sub    *stream.Sub
	events chan Event
	closed chan struct{}
	done   chan struct{}
	once   sync.Once
	err    error // valid after events is closed
}

// Subscribe adds a subscriber. accept lists the codecs that the client can
// decode; an empty list accepts each codec.
func (d *Device) Subscribe(client string, accept []string) (*Subscription, error) {
	if len(accept) > 0 && !slices.Contains(accept, d.cfg.Codec) {
		return nil, ErrCodecNotAccepted
	}
	sub, replay := d.hub.Subscribe()
	s := &Subscription{
		sub:    sub,
		events: make(chan Event),
		closed: make(chan struct{}),
		done:   make(chan struct{}),
	}
	d.log.Info("subscriber joined", "client", client)
	go s.run(replay)
	return s, nil
}

// Events gives the events in order. It is closed when the subscription
// ends; Err then gives the cause.
func (s *Subscription) Events() <-chan Event { return s.events }

// Err is stream.ErrOverflow when the client did not read fast enough, and
// nil after Close.
func (s *Subscription) Err() error { return s.err }

// Close ends the subscription.
func (s *Subscription) Close() {
	s.once.Do(func() { close(s.closed) })
	<-s.done
}

func (s *Subscription) run(replay []stream.Frame) {
	defer func() {
		select {
		case <-s.sub.Done():
			s.err = s.sub.Err()
		default:
		}
		s.sub.Close()
		close(s.events)
		close(s.done)
	}()
	for i := range replay {
		if !s.emit(Event{Frame: &replay[i]}) {
			return
		}
	}
	for {
		select {
		case <-s.closed:
			return
		case <-s.sub.Done():
			return
		case it := <-s.sub.Items():
			if !s.emit(Event{Frame: it.Frame, Interrupted: it.Interrupted}) {
				return
			}
		}
	}
}

// emit gives ev to the client. It is false when the subscription is closed
// or the hub dropped it.
func (s *Subscription) emit(ev Event) bool {
	select {
	case s.events <- ev:
		return true
	case <-s.closed:
		return false
	case <-s.sub.Done():
		return false
	}
}
