package core

import (
	"errors"
	"slices"

	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

var ErrOverflow = errors.New("the subscriber did not read fast enough")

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
	OffsetNs  int64
	WindowNs  int64
	UpdatedNs int64
}

// Event is one event delivered to a subscriber. Either Frame is non-nil or
// Interrupted is set when the phone session ended.
type Event struct {
	Frame       *Frame
	Interrupted string
}

// Subscription receives stream events on Events until Close, ErrOverflow, or
// hub shutdown. Call Close to stop delivery and close Events.
type Subscription interface {
	ID() uint64
	Events() <-chan Event
	Done() <-chan struct{}
	Err() error
	Close()
}

// StreamHub is the contract between core and the stream fan-out hub.
type StreamHub interface {
	Subscribe() Subscription
	Offset() Offset
}

// Subscribe adds a subscriber. accept lists the codecs that the client can
// decode; an empty list accepts each codec.
func (d *Device) Subscribe(client string, accept []string) (Subscription, error) {
	if len(accept) > 0 && !slices.Contains(accept, d.cfg.Codec) {
		return nil, ErrCodecNotAccepted
	}
	sub := d.hub.Subscribe()
	d.log.Info("subscriber joined", "client", client, "sub_id", sub.ID())
	return sub, nil
}
