package core_test

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/link/linktest"
	"github.com/DeanXu2357/ggge_ai/device/internal/phonesession"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

type harness struct {
	t     *testing.T
	dev   *core.Device
	clock *clock.Fake
	conn  *linktest.Connector
	dir   string
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	c := clock.NewFake(1_000_000_000, time.Date(2026, 12, 11, 9, 30, 0, 0, time.UTC))
	conn := linktest.NewConnector()
	dir := t.TempDir()
	log := slog.New(slog.NewTextHandler(io.Discard, nil))
	phone := phonesession.New(conn, c, log)
	t.Cleanup(phone.Close)
	dev := core.New(core.Config{
		Serial: "TEST", Codec: "h264", BitRate: 8_000_000,
		RecordDir: dir, RecordName: "{time}-{client}", OffsetWindow: time.Minute,
		SubscriberBuffer: 64,
	}, c, phone, log)
	return &harness{t: t, dev: dev, clock: c, conn: conn, dir: dir}
}

// connect gives the device a phone session and waits until it is used.
func (h *harness) connect() *linktest.Link {
	l := linktest.NewLink(h.clock)
	h.conn.Links <- l
	require.Eventually(h.t, func() bool { return h.dev.Status().Connected }, time.Second, time.Millisecond)
	return l
}

func (h *harness) acquire(name string) core.ControlSession {
	cs, err := h.dev.Acquire(name, 42)
	require.NoError(h.t, err)
	h.t.Cleanup(cs.Close)
	return cs
}

func waitEnded(t *testing.T, cs core.ControlSession) core.EndReason {
	t.Helper()
	select {
	case <-cs.Done():
		return cs.Reason()
	case <-time.After(time.Second):
		t.Fatal("the lease did not end")
		return 0
	}
}

// gop sends a config packet, a keyframe and n P-frames. The PTS of the
// pictures starts at 5 s on the phone clock.
func gop(l *linktest.Link, c *clock.Fake, n int) {
	l.Send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: c.Now(), Payload: []byte("cfg|")})
	for i := 0; i <= n; i++ {
		c.Advance(100 * time.Millisecond)
		l.Send(link.Packet{
			Key: i == 0, PTSMicros: 5_000_000 + int64(i)*100_000, Width: 2340, Height: 1080,
			ReceiveNs: c.Now(), Payload: []byte{byte('a' + i), '|'},
		})
	}
}

func (h *harness) waitCached(n int) {
	require.Eventually(h.t, func() bool { return h.dev.CachedLen() == n }, time.Second, time.Millisecond)
}

func next(t *testing.T, s *core.Subscription) core.Event {
	t.Helper()
	select {
	case ev, ok := <-s.Events():
		require.True(t, ok, "the subscription ended")
		return ev
	case <-time.After(time.Second):
		t.Fatal("no event")
		return core.Event{}
	}
}

func (h *harness) subscribe(name string) *core.Subscription {
	s, err := h.dev.Subscribe(name, nil)
	require.NoError(h.t, err)
	h.t.Cleanup(s.Close)
	return s
}

func TestStatusShowsPhoneAndHolder(t *testing.T) {
	h := newHarness(t)
	st := h.dev.Status()
	require.Equal(t, "TEST", st.Serial)
	require.False(t, st.Connected)
	require.Nil(t, st.Holder)
	require.Equal(t, h.dir, st.RecordDir)

	h.connect()
	h.acquire("agent")
	st = h.dev.Status()
	require.True(t, st.Connected)
	require.Equal(t, uint32(2340), st.Width, "the size comes from the phone session")
	require.Equal(t, "agent", st.Holder.Name)
	require.Equal(t, uint32(42), st.Holder.PID)
	require.Equal(t, h.clock.Now(), st.Holder.SinceNs)
}

func TestAcquireWithoutPhoneIsRefused(t *testing.T) {
	h := newHarness(t)
	_, err := h.dev.Acquire("agent", 42)
	require.ErrorIs(t, err, core.ErrPhoneNotConnected)
}

func TestSecondClientIsRefusedAtOnce(t *testing.T) {
	h := newHarness(t)
	h.connect()
	h.acquire("agent")
	_, err := h.dev.Acquire("test script", 43)
	var held *core.HeldError
	require.ErrorAs(t, err, &held)
	require.ErrorIs(t, err, core.ErrLeaseHeld)
	require.Equal(t, "agent", held.Holder.Name)
}

func TestGestureGivesServiceTimes(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	cs := h.acquire("agent")
	inj, err := cs.Gesture(context.Background(), link.Tap{X: 100, Y: 200})
	require.NoError(t, err)
	require.Equal(t, h.clock.Now(), inj.SentNs)
	require.Equal(t, h.clock.Now()+1000, inj.DoneNs)
	require.Equal(t, []link.Gesture{link.Tap{X: 100, Y: 200}}, l.Gestures())
}

func TestReleaseLetsAnotherClientAcquire(t *testing.T) {
	h := newHarness(t)
	h.connect()
	cs := h.acquire("agent")
	require.Equal(t, core.EndReleased, cs.Release())
	_, err := cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
	require.ErrorIs(t, err, core.ErrLeaseEnded)
	h.acquire("test script")
	cs.Close()
	require.NotNil(t, h.dev.Status().Holder)
}

func TestCloseReleasesLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	cs, err := h.dev.Acquire("agent", 42)
	require.NoError(t, err)
	cs.Close()
	require.Equal(t, core.EndDisconnected, waitEnded(t, cs))
	require.Nil(t, h.dev.Status().Holder)
}

func TestForceReleaseEndsLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	cs := h.acquire("agent")
	prev, ok := h.dev.ForceRelease("stuck")
	require.True(t, ok)
	require.Equal(t, "agent", prev.Name)
	require.Equal(t, core.EndForced, waitEnded(t, cs))
	_, err := cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
	require.ErrorIs(t, err, core.ErrLeaseEnded)

	_, ok = h.dev.ForceRelease("")
	require.False(t, ok)
}

func TestSubscriberGetsCacheThenLivePackets(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	gop(l, h.clock, 2)
	h.waitCached(4)

	s := h.subscribe("viewer")
	for i, want := range []struct {
		n           uint64
		config, key bool
	}{{1, true, false}, {2, false, true}, {3, false, false}, {4, false, false}} {
		f := next(t, s).Frame
		require.Equal(t, want.n, f.N, "frame %d", i)
		require.True(t, f.Replay)
		require.Equal(t, want.config, f.Packet.Config)
		require.Equal(t, want.key, f.Packet.Key)
	}
	h.clock.Advance(100 * time.Millisecond)
	l.Send(link.Packet{PTSMicros: 5_300_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("d|")})
	f := next(t, s).Frame
	require.Equal(t, uint64(5), f.N)
	require.False(t, f.Replay)
	require.Equal(t, int64(5_300_000_000), f.DeviceCaptureNs)
	// Each packet arrived with the same latency, so the derived capture time
	// is the receive time.
	require.Equal(t, h.clock.Now(), f.HostCaptureNs)
}

func TestSubscriberRefusedForUnacceptedCodec(t *testing.T) {
	h := newHarness(t)
	_, err := h.dev.Subscribe("x", []string{"h265"})
	require.ErrorIs(t, err, core.ErrCodecNotAccepted)
}

func TestSlowSubscriberIsDropped(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	s := h.subscribe("slow")
	// The subscriber reads nothing, so its buffer of 64 packets fills.
	gop(l, h.clock, 70)
	require.Eventually(t, func() bool {
		select {
		case <-s.DoneChan():
			return true
		default:
			return false
		}
	}, time.Second, time.Millisecond)
	require.ErrorIs(t, s.Err(), stream.ErrOverflow)
}

func readIndex(t *testing.T, path string) []map[string]any {
	t.Helper()
	b, err := os.ReadFile(path)
	require.NoError(t, err)
	var rows []map[string]any
	for _, line := range strings.Split(strings.TrimSpace(string(b)), "\n") {
		var m map[string]any
		require.NoError(t, json.Unmarshal([]byte(line), &m))
		rows = append(rows, m)
	}
	return rows
}

func TestRecordingStartsAtKeyframeAndStopsOnRequest(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	gop(l, h.clock, 1)
	h.waitCached(3)
	s := h.subscribe("agent")
	for range 3 {
		next(t, s)
	}
	wall := h.clock.Wall()
	s.StartRecording("", "")
	started := next(t, s).RecordingStarted
	require.Equal(t, filepath.Join(h.dir, "20261211-093000-agent.h264"), started.VideoPath)
	require.Equal(t, uint64(2), started.KeyframeN)
	require.Equal(t, uint64(4), started.FirstN)

	h.clock.Advance(100 * time.Millisecond)
	l.Send(link.Packet{PTSMicros: 5_200_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("c|")})
	require.Equal(t, uint64(4), next(t, s).Frame.N)
	s.StopRecording()
	stopped := next(t, s).RecordingStopped
	require.Equal(t, core.StopClient, stopped.Reason)
	require.Equal(t, uint64(4), stopped.LastN)

	video, err := os.ReadFile(started.VideoPath)
	require.NoError(t, err)
	require.Equal(t, "cfg|a|b|c|", string(video))
	rows := readIndex(t, started.IndexPath)
	require.Equal(t, "meta", rows[0]["type"])
	require.Equal(t, float64(wall.UnixNano()), rows[0]["start_wall_unix_ns"])
	var ns []float64
	for _, r := range rows {
		if r["type"] == "frame" {
			ns = append(ns, r["n"].(float64))
		}
	}
	require.Equal(t, []float64{1, 2, 3, 4}, ns)
	require.Equal(t, "stop", rows[len(rows)-1]["type"])
}

func TestRecordingRefusesExistingFile(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	gop(l, h.clock, 0)
	h.waitCached(2)
	require.NoError(t, os.WriteFile(filepath.Join(h.dir, "taken.index.jsonl"), nil, 0o644))
	s := h.subscribe("agent")
	next(t, s)
	next(t, s)
	s.StartRecording("", "taken")
	require.Contains(t, next(t, s).RecordingRejected.Reason, "exists")
	_, err := os.Stat(filepath.Join(h.dir, "taken.h264"))
	require.True(t, os.IsNotExist(err), "a refused recording leaves no file")

	other := t.TempDir()
	s.StartRecording(other, "run1")
	require.Equal(t, filepath.Join(other, "run1.h264"), next(t, s).RecordingStarted.VideoPath)
}

func TestRecordingEndsWhenSubscriptionCloses(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	gop(l, h.clock, 0)
	h.waitCached(2)
	s := h.subscribe("agent")
	next(t, s)
	next(t, s)
	s.StartRecording("", "r")
	require.NotNil(t, next(t, s).RecordingStarted)
	s.Close()
	rows := readIndex(t, filepath.Join(h.dir, "r.index.jsonl"))
	require.Equal(t, "STOP_REASON_DISCONNECT", rows[len(rows)-1]["reason"])
	_, ok := <-s.Events()
	require.False(t, ok, "a closed subscription sends no event")
}

func TestPhoneLostEndsLeaseRecordingAndKeepsNumbers(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t)
		l := h.connect()
		gop(l, h.clock, 0)
		h.waitCached(2)
		cs := h.acquire("agent")
		s := h.subscribe("agent")
		next(t, s)
		next(t, s)
		s.StartRecording("", "lost")
		require.NotNil(t, next(t, s).RecordingStarted)

		l.End()
		require.Equal(t, core.EndDeviceLost, waitEnded(t, cs))
		require.Equal(t, core.StopDeviceLost, next(t, s).RecordingStopped.Reason)
		require.Equal(t, linktest.ErrLost.Error(), next(t, s).Interrupted)
		require.False(t, h.dev.Status().Connected)
		_, err := h.dev.Acquire("agent", 42)
		require.ErrorIs(t, err, core.ErrPhoneNotConnected)

		l2 := h.connect()
		gop(l2, h.clock, 0)
		f := next(t, s).Frame
		require.True(t, f.Packet.Config)
		require.Equal(t, uint64(3), f.N, "numbers continue after a new phone session")
	})
}

func TestRecordingWaitsForTheFirstKeyframe(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	s := h.subscribe("agent")
	s.StartRecording("", "early")
	gop(l, h.clock, 1)
	require.True(t, next(t, s).Frame.Packet.Config)
	started := next(t, s).RecordingStarted
	require.NotNil(t, started, "the recording starts at the first keyframe")
	require.Equal(t, uint64(2), started.KeyframeN)
	require.Equal(t, uint64(2), started.FirstN)
	require.Equal(t, uint64(2), next(t, s).Frame.N)
	require.Equal(t, uint64(3), next(t, s).Frame.N)
	s.StopRecording()
	require.NotNil(t, next(t, s).RecordingStopped)
	video, err := os.ReadFile(started.VideoPath)
	require.NoError(t, err)
	require.Equal(t, "cfg|a|b|", string(video))
}

func TestSubscriberBetweenConfigAndKeyframeGetsConfig(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	s1 := h.subscribe("first")

	l.Send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("cfg|")})
	require.True(t, next(t, s1).Frame.Packet.Config)

	s2 := h.subscribe("second")
	f1 := next(t, s2).Frame
	require.NotNil(t, f1)
	require.Equal(t, uint64(1), f1.N)
	require.True(t, f1.Replay)
	require.True(t, f1.Packet.Config)

	h.clock.Advance(100 * time.Millisecond)
	l.Send(link.Packet{Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("a|")})
	f2 := next(t, s2).Frame
	require.NotNil(t, f2)
	require.Equal(t, uint64(2), f2.N)
	require.False(t, f2.Replay)
	require.True(t, f2.Packet.Key)
}

func TestRecordingWaitsForKeyframeAfterConfig(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t)
		l := h.connect()
		s := h.subscribe("agent")

		l.Send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("cfg|")})
		f1 := next(t, s).Frame
		require.NotNil(t, f1)
		require.Equal(t, uint64(1), f1.N)
		require.True(t, f1.Packet.Config)

		s.StartRecording("", "after-cfg")
		synctest.Wait()
		h.clock.Advance(100 * time.Millisecond)
		l.Send(link.Packet{Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("a|")})
		h.clock.Advance(100 * time.Millisecond)
		l.Send(link.Packet{PTSMicros: 5_100_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("b|")})

		started := next(t, s).RecordingStarted
		require.NotNil(t, started, "the recording starts at the first keyframe after config")
		require.Equal(t, uint64(2), started.KeyframeN)
		require.Equal(t, uint64(2), started.FirstN)
		require.Equal(t, uint64(2), next(t, s).Frame.N)
		require.Equal(t, uint64(3), next(t, s).Frame.N)

		s.StopRecording()
		require.Equal(t, core.StopClient, next(t, s).RecordingStopped.Reason)
		video, err := os.ReadFile(started.VideoPath)
		require.NoError(t, err)
		require.Equal(t, "cfg|a|b|", string(video))
	})
}

type fakeControlSession struct {
	done   chan struct{}
	reason core.EndReason
	once   sync.Once
}

func (f *fakeControlSession) Done() <-chan struct{} { return f.done }
func (f *fakeControlSession) Reason() core.EndReason {
	<-f.done
	return f.reason
}
func (f *fakeControlSession) Gesture(context.Context, link.Gesture) (link.Injected, error) {
	return link.Injected{}, nil
}
func (f *fakeControlSession) Release() core.EndReason {
	f.end(core.EndReleased)
	return f.Reason()
}
func (f *fakeControlSession) Close() { f.end(core.EndDisconnected) }
func (f *fakeControlSession) end(r core.EndReason) {
	f.once.Do(func() {
		f.reason = r
		close(f.done)
	})
}

type fakePhoneSession struct {
	events chan core.PhoneEvent
	mu     sync.Mutex
	holder *core.Holder
	cs     *fakeControlSession
}

func (f *fakePhoneSession) Events() <-chan core.PhoneEvent { return f.events }
func (f *fakePhoneSession) Status() (uint32, uint32, *core.Holder, bool) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.holder == nil {
		return 1280, 720, nil, true
	}
	h := *f.holder
	return 1280, 720, &h, true
}
func (f *fakePhoneSession) Acquire(client string, pid uint32) (core.ControlSession, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	h := core.Holder{Name: client, PID: pid}
	f.holder = &h
	f.cs = &fakeControlSession{done: make(chan struct{})}
	return f.cs, nil
}
func (f *fakePhoneSession) ForceRelease() (core.Holder, bool) {
	f.mu.Lock()
	h := f.holder
	cs := f.cs
	f.holder = nil
	f.cs = nil
	f.mu.Unlock()
	if h == nil {
		return core.Holder{}, false
	}
	if cs != nil {
		cs.end(core.EndForced)
	}
	return *h, true
}

func TestDeviceUsesPhoneSessionContract(t *testing.T) {
	c := clock.NewFake(1_000_000_000, time.Date(2026, 12, 11, 9, 30, 0, 0, time.UTC))
	ps := &fakePhoneSession{events: make(chan core.PhoneEvent, 4)}
	dev := core.New(core.Config{
		Serial: "FAKE", Codec: "h264", OffsetWindow: time.Minute, SubscriberBuffer: 16,
	}, c, ps, slog.New(slog.NewTextHandler(io.Discard, nil)))

	cs, err := dev.Acquire("contract-client", 7)
	require.NoError(t, err)
	st := dev.Status()
	require.True(t, st.Connected)
	require.Equal(t, uint32(1280), st.Width)
	require.Equal(t, uint32(720), st.Height)
	require.NotNil(t, st.Holder)
	require.Equal(t, "contract-client", st.Holder.Name)

	prev, ok := dev.ForceRelease("admin")
	require.True(t, ok)
	require.Equal(t, "contract-client", prev.Name)
	require.Equal(t, core.EndForced, waitEnded(t, cs))

	sub, err := dev.Subscribe("viewer", nil)
	require.NoError(t, err)
	defer sub.Close()
	pkt := link.Packet{Config: true, Width: 1280, Height: 720, ReceiveNs: c.Now(), Payload: []byte("cfg")}
	ps.events <- core.PhoneEvent{Codec: "h264", Packet: &pkt}
	require.True(t, next(t, sub).Frame.Packet.Config)
	ps.events <- core.PhoneEvent{Interrupted: "contract lost"}
	require.Equal(t, "contract lost", next(t, sub).Interrupted)

	close(ps.events)
	_, ok = <-sub.Events()
	require.False(t, ok, "closing PhoneSession.Events must cascade to Subscription")
	require.NoError(t, sub.Err())

	sub2, err := dev.Subscribe("late", nil)
	require.NoError(t, err)
	defer sub2.Close()
	_, ok = <-sub2.Events()
	require.False(t, ok, "new subscription on closed hub should end cleanly")
	require.NoError(t, sub2.Err())
}
