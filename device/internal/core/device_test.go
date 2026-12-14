package core

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/link/linktest"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

const idle = 120 * time.Second

type harness struct {
	t     *testing.T
	dev   *Device
	clock *clock.Fake
	conn  *linktest.Connector
	dir   string
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	c := clock.NewFake(1_000_000_000, time.Date(2026, 12, 11, 9, 30, 0, 0, time.UTC))
	conn := linktest.NewConnector()
	dir := t.TempDir()
	dev := New(Config{
		Serial: "TEST", Codec: "h264", BitRate: 8_000_000,
		RecordDir: dir, RecordName: "{time}-{client}", OffsetWindow: time.Minute,
		IdleTimeout: idle, SubscriberBuffer: 64,
	}, c, conn, slog.New(slog.NewTextHandler(io.Discard, nil)))
	ctx, cancel := context.WithCancel(context.Background())
	go dev.Run(ctx)
	t.Cleanup(cancel)
	return &harness{t: t, dev: dev, clock: c, conn: conn, dir: dir}
}

// connect gives the device a phone session and waits until it is used.
func (h *harness) connect() *linktest.Link {
	l := linktest.NewLink(h.clock)
	h.conn.Links <- l
	require.Eventually(h.t, func() bool { return h.dev.currentLink() == l }, time.Second, time.Millisecond)
	return l
}

func (h *harness) acquire(name string) *ControlSession {
	cs, err := h.dev.Acquire(context.Background(), name, 42)
	require.NoError(h.t, err)
	return cs
}

func waitEnded(t *testing.T, cs *ControlSession) lease.EndReason {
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
	require.Eventually(h.t, func() bool { c, _ := h.dev.hub.Cached(); return len(c) == n }, time.Second, time.Millisecond)
}

func next(t *testing.T, s *Subscription) Event {
	t.Helper()
	select {
	case ev, ok := <-s.Events():
		require.True(t, ok, "the subscription ended")
		return ev
	case <-time.After(time.Second):
		t.Fatal("no event")
		return Event{}
	}
}

func (h *harness) subscribe(name string) *Subscription {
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
	require.Equal(t, idle, st.IdleTimeout)
	require.Equal(t, h.dir, st.RecordDir)

	h.connect()
	h.acquire("agent")
	st = h.dev.Status()
	require.True(t, st.Connected)
	require.Equal(t, uint32(2340), st.Width, "the size comes from the phone session")
	require.Equal(t, "agent", st.Holder.Name)
	require.Equal(t, idle, st.Holder.IdleRemaining)
}

func TestAcquireWithoutPhoneIsRefused(t *testing.T) {
	h := newHarness(t)
	_, err := h.dev.Acquire(context.Background(), "agent", 42)
	require.ErrorIs(t, err, ErrPhoneNotConnected)
}

func TestSecondClientIsRefusedAtOnce(t *testing.T) {
	h := newHarness(t)
	h.connect()
	h.acquire("agent")
	h.clock.Advance(10 * time.Second)
	_, err := h.dev.Acquire(context.Background(), "test script", 43)
	var held *HeldError
	require.ErrorAs(t, err, &held)
	require.ErrorIs(t, err, lease.ErrHeld)
	require.Equal(t, "agent", held.Holder.Name)
	require.Equal(t, idle-10*time.Second, held.IdleRemaining)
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

func TestIdleTimeoutEndsLeaseAndActivityRenewsIt(t *testing.T) {
	h := newHarness(t)
	h.connect()
	cs := h.acquire("agent")

	h.clock.Advance(idle - time.Second)
	remain, err := cs.Renew()
	require.NoError(t, err)
	require.Equal(t, idle, remain)

	h.clock.Advance(idle - time.Second)
	_, err = cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
	require.NoError(t, err)

	h.clock.Advance(idle - time.Second)
	require.NotNil(t, h.dev.Status().Holder)
	h.clock.Advance(2 * time.Second)
	require.Equal(t, lease.IdleTimeout, waitEnded(t, cs))
	require.Nil(t, h.dev.Status().Holder)
	_, err = cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
	require.ErrorIs(t, err, lease.ErrEnded)
}

func TestReleaseLetsAnotherClientAcquire(t *testing.T) {
	h := newHarness(t)
	h.connect()
	cs := h.acquire("agent")
	require.Equal(t, lease.Released, cs.Release())
	h.acquire("test script")
}

func TestEndOfContextReleasesLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	ctx, cancel := context.WithCancel(context.Background())
	cs, err := h.dev.Acquire(ctx, "agent", 42)
	require.NoError(t, err)
	cancel()
	require.Equal(t, lease.Disconnected, waitEnded(t, cs))
	require.Nil(t, h.dev.Status().Holder)
}

func TestForceReleaseEndsLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	cs := h.acquire("agent")
	h.clock.Advance(5 * time.Second)
	prev, ok := h.dev.ForceRelease("stuck")
	require.True(t, ok)
	require.Equal(t, "agent", prev.Name)
	require.Equal(t, idle-5*time.Second, prev.IdleRemaining)
	require.Equal(t, lease.Forced, waitEnded(t, cs))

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
	require.ErrorIs(t, err, ErrCodecNotAccepted)
}

func TestSlowSubscriberIsDropped(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	s := h.subscribe("slow")
	// The subscriber reads nothing, so its buffer of 64 packets fills.
	gop(l, h.clock, 70)
	require.Eventually(t, func() bool {
		select {
		case <-s.done:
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
	require.Equal(t, StopClient, stopped.Reason)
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
	require.Equal(t, lease.DeviceLost, waitEnded(t, cs))
	require.Equal(t, StopDeviceLost, next(t, s).RecordingStopped.Reason)
	require.Equal(t, linktest.ErrLost.Error(), next(t, s).Interrupted)
	require.False(t, h.dev.Status().Connected)
	_, err := h.dev.Acquire(context.Background(), "agent", 42)
	require.ErrorIs(t, err, ErrPhoneNotConnected)

	l2 := h.connect()
	gop(l2, h.clock, 0)
	f := next(t, s).Frame
	require.True(t, f.Packet.Config)
	require.Equal(t, uint64(3), f.N, "numbers continue after a new phone session")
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
