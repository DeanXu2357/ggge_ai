package grpcserver

import (
	"context"
	"io"
	"log/slog"
	"net"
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
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/link/linktest"
)

const idle = 120 * time.Second

type harness struct {
	t      *testing.T
	clock  *clock.Fake
	conn   *linktest.Connector
	client pb.DeviceServiceClient
	dir    string
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	c := clock.NewFake(1_000_000_000, time.Date(2026, 12, 11, 9, 30, 0, 0, time.UTC))
	conn := linktest.NewConnector()
	dir := t.TempDir()
	dev := core.New(core.Config{
		Serial: "TEST", Codec: "h264", BitRate: 8_000_000,
		RecordDir: dir, RecordName: "{time}-{client}", OffsetWindow: time.Minute,
		IdleTimeout: idle, SubscriberBuffer: 64,
	}, c, conn, slog.New(slog.NewTextHandler(io.Discard, nil)))

	ctx, cancel := context.WithCancel(context.Background())
	lis := bufconn.Listen(1 << 20)
	gs := grpc.NewServer()
	pb.RegisterDeviceServiceServer(gs, New(dev))
	go func() { _ = gs.Serve(lis) }()
	go dev.Run(ctx)
	cc, err := grpc.NewClient("passthrough:///bufnet",
		grpc.WithContextDialer(func(context.Context, string) (net.Conn, error) { return lis.Dial() }),
		grpc.WithTransportCredentials(insecure.NewCredentials()))
	require.NoError(t, err)
	t.Cleanup(func() {
		cc.Close()
		gs.Stop()
		cancel()
	})
	return &harness{t: t, clock: c, conn: conn, client: pb.NewDeviceServiceClient(cc), dir: dir}
}

func (h *harness) status() *pb.Status {
	st, err := h.client.GetStatus(context.Background(), &pb.GetStatusRequest{})
	require.NoError(h.t, err)
	return st
}

// connect gives the service a phone session. The connector takes the link
// only after the previous session has ended, so a connected status shows
// the new link.
func (h *harness) connect() *linktest.Link {
	l := linktest.NewLink(h.clock)
	h.conn.Links <- l
	require.Eventually(h.t, func() bool { return h.status().GetDeviceConnected() }, time.Second, time.Millisecond)
	return l
}

type control struct {
	t  *testing.T
	st pb.DeviceService_ControlClient
	id uint64
}

func (h *harness) open(ctx context.Context, name string) (*control, *pb.ControlEvent, error) {
	st, err := h.client.Control(ctx)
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

func gestureReq(g *pb.Gesture) *pb.ControlRequest {
	return &pb.ControlRequest{Op: &pb.ControlRequest_Gesture{Gesture: g}}
}

func TestStatusAndRefusals(t *testing.T) {
	h := newHarness(t)
	st := h.status()
	require.Equal(t, "TEST", st.GetDeviceSerial())
	require.False(t, st.GetDeviceConnected())
	require.Nil(t, st.GetHolder())
	require.Equal(t, idle.Seconds(), st.GetIdleTimeoutS())
	require.Equal(t, h.dir, st.GetDefaultRecordingDir())
	require.Equal(t, pb.Codec_CODEC_H264, st.GetStream().GetCodec())
	require.Equal(t, ContractVersion, st.GetContractVersion())

	_, _, err := h.open(context.Background(), "agent")
	require.Equal(t, codes.Unavailable, status.Code(err), "no phone")

	sub, err := h.client.Subscribe(context.Background())
	require.NoError(t, err)
	require.NoError(t, sub.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_Open{Open: &pb.Subscribe{
		ClientName: "x", Accept: []pb.Codec{pb.Codec_CODEC_H265}}}}))
	_, err = sub.Recv()
	require.Equal(t, codes.FailedPrecondition, status.Code(err), "codec not accepted")
}

func TestControlStream(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	require.Equal(t, uint32(2340), h.status().GetScreenWidth())

	c, ev, err := h.open(context.Background(), "agent")
	require.NoError(t, err)
	require.Equal(t, uint64(1), ev.GetRequestId())
	require.Equal(t, idle.Seconds(), ev.GetGranted().GetIdleTimeoutS())
	require.Equal(t, "agent", h.status().GetHolder().GetClientName())

	_, _, err = h.open(context.Background(), "test script")
	require.Equal(t, codes.FailedPrecondition, status.Code(err))
	require.Contains(t, status.Convert(err).Message(), `"agent"`)

	ev, err = c.do(gestureReq(&pb.Gesture{Kind: &pb.Gesture_Tap{Tap: &pb.Tap{Point: &pb.Point{X: 100, Y: 200}}}}))
	require.NoError(t, err)
	require.Equal(t, uint64(2), ev.GetRequestId())
	require.Equal(t, h.clock.Now(), ev.GetGestureDone().GetHostSentNs())
	require.Equal(t, h.clock.Now()+1000, ev.GetGestureDone().GetHostDoneNs())

	_, err = c.do(gestureReq(&pb.Gesture{Kind: &pb.Gesture_Key{Key: &pb.Key{Code: "KEYCODE_BACK"}}}))
	require.NoError(t, err)
	_, err = c.do(gestureReq(&pb.Gesture{Kind: &pb.Gesture_Swipe{Swipe: &pb.Swipe{
		Start: &pb.Point{X: 1, Y: 2}, End: &pb.Point{X: 3, Y: 4}, DurationS: 0.5}}}))
	require.NoError(t, err)
	require.Equal(t, []link.Gesture{
		link.Tap{X: 100, Y: 200},
		link.Key{Code: 4},
		link.Swipe{X1: 1, Y1: 2, X2: 3, Y2: 4, Duration: 500 * time.Millisecond},
	}, l.Gestures())

	ev, err = c.do(gestureReq(&pb.Gesture{Kind: &pb.Gesture_Key{Key: &pb.Key{Code: "NOT_A_KEY"}}}))
	require.NoError(t, err)
	require.Contains(t, ev.GetError().GetMessage(), "unknown key code")
	require.NotNil(t, h.status().GetHolder(), "a bad request keeps the lease")

	ev, err = c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Renew{Renew: &pb.Renew{}}})
	require.NoError(t, err)
	require.Equal(t, idle.Seconds(), ev.GetRenewed().GetIdleRemainingS())

	ev, err = c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Release{Release: &pb.Release{}}})
	require.NoError(t, err)
	require.Equal(t, uint64(7), ev.GetRequestId())
	require.Equal(t, pb.LeaseEndReason_LEASE_END_REASON_RELEASED, ev.GetEnded().GetReason())
	_, err = c.st.Recv()
	require.ErrorIs(t, err, io.EOF)
	require.Nil(t, h.status().GetHolder())
}

func TestLeaseEndIsSentOnTheStream(t *testing.T) {
	h := newHarness(t)
	h.connect()
	c, _, err := h.open(context.Background(), "agent")
	require.NoError(t, err)
	r, err := h.client.ForceRelease(context.Background(), &pb.ForceReleaseRequest{Reason: "stuck"})
	require.NoError(t, err)
	require.True(t, r.GetReleased())
	require.Equal(t, "agent", r.GetPrevious().GetClientName())
	ev, err := c.st.Recv()
	require.NoError(t, err)
	require.Equal(t, pb.LeaseEndReason_LEASE_END_REASON_FORCED, ev.GetEnded().GetReason())
	_, err = c.st.Recv()
	require.ErrorIs(t, err, io.EOF)
}

func TestClosedControlStreamReleasesLease(t *testing.T) {
	h := newHarness(t)
	h.connect()
	ctx, cancel := context.WithCancel(context.Background())
	_, _, err := h.open(ctx, "agent")
	require.NoError(t, err)
	cancel()
	require.Eventually(t, func() bool { return h.status().GetHolder() == nil }, time.Second, time.Millisecond)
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

func TestSubscribeStream(t *testing.T) {
	h := newHarness(t)
	l := h.connect()
	// The first subscriber can join before or after these packets, so it
	// reads them as live packets or as replay.
	live := h.subscribe("viewer")
	l.Send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("cfg|")})
	h.clock.Advance(100 * time.Millisecond)
	l.Send(link.Packet{Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("a|")})
	require.True(t, live.next().GetFrame().GetConfig())
	f := live.next().GetFrame()
	require.Equal(t, uint64(2), f.GetN())
	require.True(t, f.GetKeyframe())
	require.Equal(t, pb.Codec_CODEC_H264, f.GetCodec())
	require.Equal(t, uint32(2340), f.GetWidth())
	require.Equal(t, int64(5_000_000_000), f.GetDeviceCaptureNs())
	require.Equal(t, h.clock.Now(), f.GetHostReceiveNs())
	require.Equal(t, []byte("a|"), f.GetPayload())

	s := h.subscribe("agent")
	require.True(t, s.next().GetFrame().GetReplay())
	require.True(t, s.next().GetFrame().GetReplay())
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{FileName: "r"}}}))
	started := s.next().GetRecordingStarted()
	require.Equal(t, uint64(2), started.GetKeyframeN())
	require.Equal(t, uint64(3), started.GetFirstN())
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StopRecording{StopRecording: &pb.StopRecording{}}}))
	stopped := s.next().GetRecordingStopped()
	require.Equal(t, started.GetRecordingId(), stopped.GetRecordingId())
	require.Equal(t, pb.StopReason_STOP_REASON_CLIENT, stopped.GetReason())
	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{FileName: "r"}}}))
	require.Contains(t, s.next().GetRecordingRejected().GetReason(), "exists")

	h.clock.Advance(100 * time.Millisecond)
	l.Send(link.Packet{PTSMicros: 5_100_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("b|")})
	f = s.next().GetFrame()
	require.Equal(t, uint64(3), f.GetN())
	require.False(t, f.GetReplay())

	l.End()
	require.NotEmpty(t, s.next().GetInterrupted().GetReason())

	require.NoError(t, s.st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_Open{Open: &pb.Subscribe{ClientName: "again"}}}))
	_, err := s.st.Recv()
	require.Equal(t, codes.InvalidArgument, status.Code(err))
}
