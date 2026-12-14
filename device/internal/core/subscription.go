package core

import (
	"errors"
	"path/filepath"
	"slices"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/record"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

type StopReason int

const (
	StopClient StopReason = iota + 1
	StopDisconnect
	StopDeviceLost
	StopError
)

func (r StopReason) String() string {
	switch r {
	case StopClient:
		return "STOP_REASON_CLIENT"
	case StopDisconnect:
		return "STOP_REASON_DISCONNECT"
	case StopDeviceLost:
		return "STOP_REASON_DEVICE_LOST"
	case StopError:
		return "STOP_REASON_ERROR"
	}
	return "STOP_REASON_UNSPECIFIED"
}

type RecordingStarted struct {
	ID              string
	VideoPath       string
	IndexPath       string
	StartWallUnixNs int64
	FirstN          uint64
	KeyframeN       uint64
	Offset          stream.Offset
}

type RecordingStopped struct {
	ID     string
	LastN  uint64
	Reason StopReason
}

type RecordingRejected struct {
	Reason string
	Path   string
}

// Event is one event of a subscription. Exactly one field is set.
type Event struct {
	Frame             *stream.Frame
	RecordingStarted  *RecordingStarted
	RecordingStopped  *RecordingStopped
	RecordingRejected *RecordingRejected
	// Interrupted is the cause when the phone session ended. The next
	// session starts with a new config packet.
	Interrupted string
}

// Subscription sends each packet of the stream to one client, first the
// cached packets as replay, then the live packets. The client can record
// the stream from now on; the recording ends with the subscription.
type Subscription struct {
	d      *Device
	client string
	sub    *stream.Sub
	events chan Event
	cmds   chan command
	closed chan struct{}
	done   chan struct{}
	once   sync.Once
	err    error // valid after events is closed

	// The run goroutine owns the fields below.
	rec     *record.Recorder
	pending *pendingRecording
}

type command struct {
	start   bool
	dir     string
	name    string
	stopped bool
}

type pendingRecording struct {
	dir, name string
	wall      time.Time
}

// Subscribe adds a subscriber. accept lists the codecs that the client can
// decode; an empty list accepts each codec.
func (d *Device) Subscribe(client string, accept []string) (*Subscription, error) {
	if len(accept) > 0 && !slices.Contains(accept, d.cfg.Codec) {
		return nil, ErrCodecNotAccepted
	}
	sub, replay := d.hub.Subscribe()
	s := &Subscription{
		d:      d,
		client: client,
		sub:    sub,
		events: make(chan Event),
		cmds:   make(chan command),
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

// StartRecording records the stream from now on. dir and name replace the
// defaults when they are not empty. The result comes as an event.
//
// StartRecording and StopRecording return after the subscription takes the
// request, so a packet published later comes after the request. Do not call
// them from the goroutine that reads Events: they wait while an event waits.
func (s *Subscription) StartRecording(dir, name string) {
	s.send(command{start: true, dir: dir, name: name})
}

// StopRecording stops the recording. The result comes as an event.
func (s *Subscription) StopRecording() { s.send(command{stopped: true}) }

func (s *Subscription) send(c command) {
	select {
	case s.cmds <- c:
	case <-s.done:
	}
}

// Close ends the subscription. A recording stops without an event. Close
// returns after the recording files are closed.
func (s *Subscription) Close() {
	s.once.Do(func() { close(s.closed) })
	<-s.done
}

func (s *Subscription) run(replay []stream.Frame) {
	defer func() {
		reason := StopDisconnect
		select {
		case <-s.sub.Done():
			s.err = s.sub.Err()
			if s.err != nil {
				reason = StopError
			}
		default:
		}
		s.sub.Close()
		s.stopRecording(reason)
		close(s.events)
		close(s.done)
	}()
	for i := range replay {
		if !s.frame(&replay[i]) {
			return
		}
	}
	for {
		select {
		case <-s.closed:
			return
		case <-s.sub.Done():
			return
		case c := <-s.cmds:
			if !s.command(c) {
				return
			}
		case it := <-s.sub.Items():
			if !s.item(it) {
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

func (s *Subscription) item(it stream.Item) bool {
	switch {
	case it.Frame != nil:
		return s.frame(it.Frame)
	case it.Offset != nil:
		if s.rec != nil {
			if err := s.rec.WriteOffset(*it.Offset); err != nil {
				return s.recordFailed(err)
			}
		}
		return true
	default:
		if !s.stopRecording(StopDeviceLost) {
			return false
		}
		return s.emit(Event{Interrupted: it.Interrupted})
	}
}

func (s *Subscription) frame(f *stream.Frame) bool {
	if s.pending != nil && !f.Replay && f.Packet.Key {
		p := s.pending
		s.pending = nil
		if !s.begin(p, f.N) {
			return false
		}
	}
	if s.rec != nil && !f.Replay {
		if err := s.rec.Write(*f); err != nil && !s.recordFailed(err) {
			return false
		}
	}
	return s.emit(Event{Frame: f})
}

func (s *Subscription) recordFailed(err error) bool {
	s.d.log.Error("recording failed", "client", s.client, "err", err)
	return s.stopRecording(StopError)
}

func (s *Subscription) command(c command) bool {
	if c.start {
		return s.startRecording(c.dir, c.name)
	}
	switch {
	case s.pending != nil:
		s.pending = nil
		return s.rejected(errors.New("the recording stopped before the first keyframe"), "")
	case s.rec == nil:
		return s.rejected(errors.New("no recording is running"), "")
	}
	return s.stopRecording(StopClient)
}

func (s *Subscription) startRecording(dir, name string) bool {
	if s.rec != nil || s.pending != nil {
		return s.rejected(errors.New("a recording is already running on this subscription"), "")
	}
	p := &pendingRecording{dir: dir, name: name, wall: s.d.clock.Wall()}
	if p.dir == "" {
		p.dir = s.d.cfg.RecordDir
	}
	if p.name == "" {
		p.name = record.Name(s.d.cfg.RecordName, p.wall, s.client)
	}
	cached, lastN := s.d.hub.Cached()
	if len(cached) == 0 {
		// The stream has no keyframe yet, for example just after the phone
		// session started. The recording starts at the first keyframe.
		s.pending = p
		return true
	}
	return s.begin(p, lastN+1)
}

func (s *Subscription) begin(p *pendingRecording, firstN uint64) bool {
	cached, _ := s.d.hub.Cached()
	rec, err := record.Start(p.dir, p.name, cached, firstN, p.wall, s.d.hub.Offset())
	if err != nil {
		return s.rejected(err, filepath.Join(p.dir, p.name))
	}
	s.rec = rec
	s.d.log.Info("recording started", "client", s.client, "video", rec.VideoPath)
	return s.emit(Event{RecordingStarted: &RecordingStarted{
		ID:              rec.ID,
		VideoPath:       rec.VideoPath,
		IndexPath:       rec.IndexPath,
		StartWallUnixNs: rec.Meta.StartWallUnixNs,
		FirstN:          rec.Meta.FirstN,
		KeyframeN:       rec.Meta.KeyframeN,
		Offset:          rec.Meta.Offset,
	}})
}

func (s *Subscription) rejected(err error, path string) bool {
	return s.emit(Event{RecordingRejected: &RecordingRejected{Reason: err.Error(), Path: path}})
}

// stopRecording closes the recording, if there is one. It tells the client,
// except when the subscription ends: then the client has gone or reads too
// slowly, and the index holds the reason.
func (s *Subscription) stopRecording(reason StopReason) bool {
	if s.rec == nil {
		return true
	}
	rec := s.rec
	s.rec = nil
	if err := rec.Close(reason.String()); err != nil {
		s.d.log.Error("close the recording", "err", err)
	}
	s.d.log.Info("recording stopped", "client", s.client, "video", rec.VideoPath, "reason", reason)
	if reason == StopDisconnect || reason == StopError && s.err != nil {
		return true
	}
	return s.emit(Event{RecordingStopped: &RecordingStopped{ID: rec.ID, LastN: rec.LastN(), Reason: reason}})
}
