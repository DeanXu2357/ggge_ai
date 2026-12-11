package service

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/stretchr/testify/require"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/grpc/test/bufconn"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const idle = 120 * time.Second

type harness struct {
	t      *testing.T
	svc    *Service
	clock  *clock.Fake
	conn   *fakeConnector
	client pb.DeviceServiceClient
	dir    string
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	c := clock.NewFake(1_000_000_000, time.Date(2026, 12, 11, 9, 30, 0, 0, time.UTC))
	conn := &fakeConnector{links: make(chan link.Link)}
	dir := t.TempDir()
	log := slog.New(slog.NewTextHandler(io.Discard, nil))
	svc := New(Config{
		Serial: "TEST", Codec: pb.Codec_CODEC_H264, BitRate: 8_000_000,
		RecordDir: dir, RecordName: "{time}-{client}", OffsetWindow: time.Minute,
	}, c, conn, idle, 64, log)

	ctx, cancel := context.WithCancel(context.Background())
	lis := bufconn.Listen(1 << 20)
	gs := grpc.NewServer()
	pb.RegisterDeviceServiceServer(gs, svc)
	go func() { _ = gs.Serve(lis) }()
	go svc.Run(ctx)
	cc, err := grpc.NewClient("passthrough:///bufnet",
		grpc.WithContextDialer(func(context.Context, string) (net.Conn, error) { return lis.Dial() }),
		grpc.WithTransportCredentials(insecure.NewCredentials()))
	require.NoError(t, err)
	t.Cleanup(func() {
		cc.Close()
		gs.Stop()
		cancel()
	})
	return &harness{t: t, svc: svc, clock: c, conn: conn, client: pb.NewDeviceServiceClient(cc), dir: dir}
}

// connect gives the service a phone session and waits until it is used.
func (h *harness) connect() *fakeLink {
	l := newFakeLink(h.clock)
	h.conn.links <- l
	require.Eventually(h.t, func() bool { return h.svc.currentLink() == l }, time.Second, time.Millisecond)
	return l
}

func (h *harness) status() *pb.Status {
	st, err := h.client.GetStatus(context.Background(), &pb.GetStatusRequest{})
	require.NoError(h.t, err)
	return st
}

type control struct {
	t  *testing.T
	st pb.DeviceService_ControlClient
	id uint64
}

func (h *harness) open(name string) (*control, *pb.ControlEvent, error) {
	st, err := h.client.Control(context.Background())
	require.NoError(h.t, err)
	c := &control{t: h.t, st: st}
	ev, err := c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Open{Open: &pb.OpenLease{ClientName: name, ClientPid: 42}}})
	return c, ev, err
}

func (c *control) do(req *pb.ControlRequest) (*pb.ControlEvent, error) {
	c.id++
	req.RequestId = c.id
	require.NoError(c.t, c.st.Send(req))
	return c.st.Recv()
}

func tap(x, y int32) *pb.ControlRequest {
	return &pb.ControlRequest{Op: &pb.ControlRequest_Gesture{Gesture: &pb.Gesture{Kind: &pb.Gesture_Tap{Tap: &pb.Tap{Point: &pb.Point{X: x, Y: y}}}}}}
}

func TestStatusShowsNoHolderAndNoPhone(t *testing.T) {
	h := newHarness(t)
	st := h.status()
	require.Equal(t, "TEST", st.GetDeviceSerial())
	require.False(t, st.GetDeviceConnected())
	require.Nil(t, st.GetHolder())
	require.Equal(t, idle.Seconds(), st.GetIdleTimeoutS())
	require.Equal(t, h.dir, st.GetDefaultRecordingDir())
}

func TestLeaseWithoutPhoneIsRefused(t *testing.T) {
	h := newHarness(t)
	_, _, err := h.open("agent")
	require.Equal(t, codes.Unavailable, status.Code(err))
}

func TestSecondClientIsRefusedAtOnce(t *testing.T) {
	h := newHarness(t)
	h.connect()
	_, ev, err := h.open("agent")
	require.NoError(t, err)
	require.Equal(t, idle.Seconds(), ev.GetGranted().GetIdleTimeoutS())
	require.Equal(t, "agent", h.status().GetHolder().GetClientName())

	_, _, err = h.open("test script")
	require.Equal(t, codes.FailedPrecondition, status.Code(err))
	require.Contains(t, status.Convert(err).Message(), `"agent"`)
}

func TestGestureReplyGivesServiceTimes(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	c, _, err := h.open("agent")
	require.NoError(t, err)
	ev, err := c.do(tap(100, 200))
	require.NoError(t, err)
	require.Equal(t, uint64(2), ev.GetRequestId())
	done := ev.GetGestureDone()
	require.Equal(t, h.clock.Now(), done.GetHostSentNs())
	require.Equal(t, h.clock.Now()+1000, done.GetHostDoneNs())
	require.Equal(t, []link.Gesture{link.Tap{X: 100, Y: 200}}, l.sentGestures())

	key := &pb.ControlRequest{Op: &pb.ControlRequest_Gesture{Gesture: &pb.Gesture{Kind: &pb.Gesture_Key{Key: &pb.Key{Code: "KEYCODE_BACK"}}}}}
	_, err = c.do(key)
	require.NoError(t, err)
	require.Equal(t, link.Key{Code: 4}, l.sentGestures()[1])

	bad := &pb.ControlRequest{Op: &pb.ControlRequest_Gesture{Gesture: &pb.Gesture{Kind: &pb.Gesture_Key{Key: &pb.Key{Code: "NOT_A_KEY"}}}}}
	ev, err = c.do(bad)
	require.NoError(t, err)
	require.Contains(t, ev.GetError().GetMessage(), "unknown key code")
	require.NotNil(t, h.status().GetHolder(), "a bad request keeps the lease")
}

func TestIdleTimeoutEndsLeaseAndActivityRenewsIt(t *testing.T) {
	h := newHarness(t)
	h.connect()
	c, _, err := h.open("agent")
	require.NoError(t, err)

	h.clock.Advance(idle - time.Second)
	ev, err := c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Renew{Renew: &pb.Renew{}}})
	require.NoError(t, err)
	require.Equal(t, idle.Seconds(), ev.GetRenewed().GetIdleRemainingS())

	h.clock.Advance(idle - time.Second)
	_, err = c.do(tap(1, 1))
	require.NoError(t, err)

	h.clock.Advance(idle - time.Second)
	require.NotNil(t, h.status().GetHolder())
	h.clock.Advance(2 * time.Second)
	ev, err = c.st.Recv()
	require.NoError(t, err)
	require.Equal(t, pb.LeaseEndReason_LEASE_END_REASON_IDLE_TIMEOUT, ev.GetEnded().GetReason())
	_, err = c.st.Recv()
	require.ErrorIs(t, err, io.EOF)
	require.Nil(t, h.status().GetHolder())
}

func TestReleaseLetsAnotherClientAcquire(t *testing.T) {
	h := newHarness(t)
	h.connect()
	c, _, err := h.open("agent")
	require.NoError(t, err)
	ev, err := c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Release{Release: &pb.Release{}}})
	require.NoError(t, err)
	require.Equal(t, pb.LeaseEndReason_LEASE_END_REASON_RELEASED, ev.GetEnded().GetReason())
	_, ev, err = h.open("test script")
	require.NoError(t, err)
	require.NotNil(t, ev.GetGranted())
}

func TestClosedStreamReleasesLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	c, _, err := h.open("agent")
	require.NoError(t, err)
	require.NoError(t, c.st.CloseSend())
	require.Eventually(t, func() bool { return h.status().GetHolder() == nil }, time.Second, time.Millisecond)
}

func TestForceReleaseEndsLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	c, _, err := h.open("agent")
	require.NoError(t, err)
	r, err := h.client.ForceRelease(context.Background(), &pb.ForceReleaseRequest{Reason: "stuck"})
	require.NoError(t, err)
	require.True(t, r.GetReleased())
	require.Equal(t, "agent", r.GetPrevious().GetClientName())
	ev, err := c.st.Recv()
	require.NoError(t, err)
	require.Equal(t, pb.LeaseEndReason_LEASE_END_REASON_FORCED, ev.GetEnded().GetReason())

	r, err = h.client.ForceRelease(context.Background(), &pb.ForceReleaseRequest{})
	require.NoError(t, err)
	require.False(t, r.GetReleased())
}

// gop sends a config packet, a keyframe and n P-frames. The PTS of the
// pictures starts at 5 s on the phone clock.
func gop(l *fakeLink, c *clock.Fake, n int) {
	l.send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: c.Now(), Payload: []byte("cfg|")})
	for i := 0; i <= n; i++ {
		c.Advance(100 * time.Millisecond)
		l.send(link.Packet{
			Key: i == 0, PTSMicros: 5_000_000 + int64(i)*100_000, Width: 2340, Height: 1080,
			ReceiveNs: c.Now(), Payload: []byte{byte('a' + i), '|'},
		})
	}
}

func (h *harness) waitCached(n int) {
	require.Eventually(h.t, func() bool { c, _ := h.svc.hub.Cached(); return len(c) == n }, time.Second, time.Millisecond)
}

type sub struct {
	t  *testing.T
	st pb.DeviceService_SubscribeClient
}

func (h *harness) subscribe(name string) *sub {
	st, err := h.client.Subscribe(context.Background())
	require.NoError(h.t, err)
	require.NoError(h.t, st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_Open{Open: &pb.Subscribe{ClientName: name}}}))
	return &sub{t: h.t, st: st}
}

func (s *sub) next() *pb.SubscribeEvent {
	ev, err := s.st.Recv()
	require.NoError(s.t, err)
	return ev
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
		f := s.next().GetFrame()
		require.Equal(t, want.n, f.GetN(), "frame %d", i)
		require.True(t, f.GetReplay())
		require.Equal(t, want.config, f.GetConfig())
		require.Equal(t, want.key, f.GetKeyframe())
		require.Equal(t, pb.Codec_CODEC_H264, f.GetCodec())
		require.Equal(t, uint32(2340), f.GetWidth())
	}
	h.clock.Advance(100 * time.Millisecond)
	l.send(link.Packet{PTSMicros: 5_300_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("d|")})
	f := s.next().GetFrame()
	require.Equal(t, uint64(5), f.GetN())
	require.False(t, f.GetReplay())
	require.Equal(t, int64(5_300_000_000), f.GetDeviceCaptureNs())
	require.Equal(t, h.clock.Now(), f.GetHostReceiveNs())
	// Each packet arrived with the same latency, so the derived capture time
	// is the receive time.
	require.Equal(t, h.clock.Now(), f.GetHostCaptureNs())
}

func TestSubscriberRefusedForUnacceptedCodec(t *testing.T) {
	h := newHarness(t)
	st, err := h.client.Subscribe(context.Background())
	require.NoError(t, err)
	require.NoError(t, st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_Open{Open: &pb.Subscribe{
		ClientName: "x", Accept: []pb.Codec{pb.Codec_CODEC_H265}}}}))
	_, err = st.Recv()
	require.Equal(t, codes.FailedPrecondition, status.Code(err))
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
		s.next()
	}
	wall := h.clock.Wall()
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{}}}))
	started := s.next().GetRecordingStarted()
	require.Equal(t, filepath.Join(h.dir, "20261211-093000-agent.h264"), started.GetVideoPath())
	require.Equal(t, uint64(2), started.GetKeyframeN())
	require.Equal(t, uint64(4), started.GetFirstN())

	h.clock.Advance(100 * time.Millisecond)
	l.send(link.Packet{PTSMicros: 5_200_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("c|")})
	require.Equal(t, uint64(4), s.next().GetFrame().GetN())
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StopRecording{StopRecording: &pb.StopRecording{}}}))
	stopped := s.next().GetRecordingStopped()
	require.Equal(t, pb.StopReason_STOP_REASON_CLIENT, stopped.GetReason())
	require.Equal(t, uint64(4), stopped.GetLastN())

	video, err := os.ReadFile(started.GetVideoPath())
	require.NoError(t, err)
	require.Equal(t, "cfg|a|b|c|", string(video))
	rows := readIndex(t, started.GetIndexPath())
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
	s.next()
	s.next()
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{FileName: "taken"}}}))
	rej := s.next().GetRecordingRejected()
	require.Contains(t, rej.GetReason(), "exists")
	_, err := os.Stat(filepath.Join(h.dir, "taken.h264"))
	require.True(t, os.IsNotExist(err), "a refused recording leaves no file")

	other := t.TempDir()
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{Directory: other, FileName: "run1"}}}))
	require.Equal(t, filepath.Join(other, "run1.h264"), s.next().GetRecordingStarted().GetVideoPath())
}

func TestRecordingEndsWhenSubscriptionCloses(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	gop(l, h.clock, 0)
	h.waitCached(2)
	ctx, cancel := context.WithCancel(context.Background())
	st, err := h.client.Subscribe(ctx)
	require.NoError(t, err)
	require.NoError(t, st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_Open{Open: &pb.Subscribe{ClientName: "agent"}}}))
	require.NoError(t, st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{FileName: "r"}}}))
	for {
		ev, err := st.Recv()
		require.NoError(t, err)
		if ev.GetRecordingStarted() != nil {
			break
		}
	}
	cancel()
	index := filepath.Join(h.dir, "r.index.jsonl")
	require.Eventually(t, func() bool {
		b, _ := os.ReadFile(index)
		return strings.Contains(string(b), `"type":"stop"`)
	}, time.Second, time.Millisecond)
	rows := readIndex(t, index)
	require.Equal(t, "STOP_REASON_DISCONNECT", rows[len(rows)-1]["reason"])
}

func TestPhoneLostEndsLeaseRecordingAndKeepsNumbers(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	gop(l, h.clock, 0)
	h.waitCached(2)
	c, _, err := h.open("agent")
	require.NoError(t, err)
	s := h.subscribe("agent")
	s.next()
	s.next()
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{FileName: "lost"}}}))
	require.NotNil(t, s.next().GetRecordingStarted())

	l.end()
	ev, err := c.st.Recv()
	require.NoError(t, err)
	require.Equal(t, pb.LeaseEndReason_LEASE_END_REASON_DEVICE_LOST, ev.GetEnded().GetReason())
	require.Equal(t, pb.StopReason_STOP_REASON_DEVICE_LOST, s.next().GetRecordingStopped().GetReason())
	require.Contains(t, s.next().GetInterrupted().GetReason(), "fake phone lost")
	require.False(t, h.status().GetDeviceConnected())

	l2 := h.connect()
	gop(l2, h.clock, 0)
	f := s.next().GetFrame()
	require.True(t, f.GetConfig())
	require.Equal(t, uint64(3), f.GetN(), "numbers continue after a new phone session")
}

func TestRecordingWaitsForTheFirstKeyframe(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	s := h.subscribe("agent")
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{FileName: "early"}}}))
	// The request must reach the service before the first packet. A pending
	// request sends no event, so wait.
	time.Sleep(50 * time.Millisecond)
	gop(l, h.clock, 1)
	require.True(t, s.next().GetFrame().GetConfig())
	started := s.next().GetRecordingStarted()
	require.NotNil(t, started, "the recording starts at the first keyframe")
	require.Equal(t, uint64(2), started.GetKeyframeN())
	require.Equal(t, uint64(2), started.GetFirstN())
	require.Equal(t, uint64(2), s.next().GetFrame().GetN())
	require.Equal(t, uint64(3), s.next().GetFrame().GetN())
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StopRecording{StopRecording: &pb.StopRecording{}}}))
	require.NotNil(t, s.next().GetRecordingStopped())
	video, err := os.ReadFile(started.GetVideoPath())
	require.NoError(t, err)
	require.Equal(t, "cfg|a|b|", string(video))
}
