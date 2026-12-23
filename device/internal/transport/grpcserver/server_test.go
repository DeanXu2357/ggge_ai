package grpcserver

import (
	"context"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"math"
	"net"
	"runtime/debug"
	"testing"
	"time"

	"github.com/stretchr/testify/require"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/grpc/test/bufconn"
	"google.golang.org/protobuf/proto"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/link/linktest"
	"github.com/DeanXu2357/ggge_ai/device/internal/phonesession"
)

type harness struct {
	t      *testing.T
	clock  *clock.Fake
	conn   *linktest.Connector
	reader *fakeReader
	client pb.DeviceServiceClient
}

// fakeReader gives one answer about the phone, and keeps the package that
// the client named.
type fakeReader struct {
	phone core.Phone
	err   error
	asked string
}

func (r *fakeReader) ReadPhone(_ context.Context, gamePackage string) (core.Phone, error) {
	r.asked = gamePackage
	return r.phone, r.err
}

func newHarness(t *testing.T) *harness { return newHarnessOn(t, "phone") }

func newHarnessOn(t *testing.T, platformKind string) *harness {
	t.Helper()
	c := clock.NewFake(1_000_000_000)
	conn := linktest.NewConnector()
	log := slog.New(slog.NewTextHandler(io.Discard, nil))
	phone := phonesession.New(conn, phonesession.Config{
		Serial: "TEST", Codec: "h264", BitRate: 8_000_000,
		OffsetWindow: time.Minute, Buffer: 64,
	}, c, log)

	lis := bufconn.Listen(1 << 20)
	gs := grpc.NewServer()
	reader := &fakeReader{}
	pb.RegisterDeviceServiceServer(gs, New(phone, reader, Parameters{
		PlatformKind: platformKind, GesturePath: "scrcpy", ScrcpyServerVersion: "5.0.1",
	}))
	go func() { _ = gs.Serve(lis) }()
	cc, err := grpc.NewClient("passthrough:///bufnet",
		grpc.WithContextDialer(func(context.Context, string) (net.Conn, error) { return lis.Dial() }),
		grpc.WithTransportCredentials(insecure.NewCredentials()))
	require.NoError(t, err)
	t.Cleanup(func() {
		cc.Close()
		gs.Stop()
		phone.Close()
	})
	return &harness{t: t, clock: c, conn: conn, reader: reader, client: pb.NewDeviceServiceClient(cc)}
}

func (h *harness) status() *pb.Status {
	st, err := h.client.GetStatus(context.Background(), &pb.GetStatusRequest{})
	require.NoError(h.t, err)
	return st
}

// connect gives the service a phone session, and waits until the status
// shows it.
func (h *harness) connect() *linktest.Link {
	l := linktest.NewLink(h.clock)
	h.conn.Links <- l
	require.Eventually(h.t, func() bool {
		return h.status().GetPhoneState() == pb.PhoneState_PHONE_STATE_CONNECTED
	}, time.Second, time.Millisecond)
	return l
}

type control struct {
	t  *testing.T
	st pb.DeviceService_ControlClient
	id uint64
}

func (h *harness) open(ctx context.Context, name string, accept ...pb.Codec) (*control, *pb.ControlEvent, error) {
	st, err := h.client.Control(ctx)
	require.NoError(h.t, err)
	c := &control{t: h.t, st: st}
	ev, err := c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Open{Open: &pb.OpenControl{ClientName: name, ClientPid: 42, Accept: accept}}})
	return c, ev, err
}

func (c *control) next() *pb.ControlEvent {
	ev, err := c.st.Recv()
	require.NoError(c.t, err)
	return ev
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
	require.Equal(t, pb.PhoneState_PHONE_STATE_IDLE, st.GetPhoneState())
	require.Nil(t, st.GetHolder())
	require.Equal(t, pb.Codec_CODEC_H264, st.GetStream().GetCodec())
	require.Equal(t, ContractVersion, st.GetContractVersion())

	_, _, err := h.open(context.Background(), "x", pb.Codec_CODEC_H265)
	require.Equal(t, codes.FailedPrecondition, status.Code(err), "codec not accepted")
	require.Contains(t, status.Convert(err).Message(), "h264")
}

func TestEnvironmentGivesTheServiceThePhoneAndTheParameters(t *testing.T) {
	h := newHarness(t)
	h.reader.phone = core.Phone{
		Manufacturer: "samsung", Model: "SM-G9900", Hardware: "qcom",
		AndroidVersion: "12", AndroidSDK: 31, BuildFingerprint: "samsung/r9q",
		Display: core.Display{Width: 1080, Height: 2340, Density: 480},
		Game: core.Game{
			Package: "com.example.game", VersionName: "2.9.0", VersionCode: 26120900,
			UpdatedAt: "2026-12-17 12:46:08",
		},
	}

	env, err := h.client.GetEnvironment(context.Background(), &pb.GetEnvironmentRequest{GamePackage: "com.example.game"})

	require.NoError(t, err)
	require.Equal(t, "com.example.game", h.reader.asked)
	want := &pb.Environment{
		Service: &pb.ServiceVersion{ContractVersion: ContractVersion, Build: serviceBuild, ScrcpyServerVersion: "5.0.1"},
		Platform: &pb.PlatformVersion{
			Serial: "TEST", Kind: pb.PlatformKind_PLATFORM_KIND_PHONE, Manufacturer: "samsung", Model: "SM-G9900",
			Hardware: "qcom", AndroidVersion: "12", AndroidSdk: 31, BuildFingerprint: "samsung/r9q",
		},
		Game: &pb.GameVersion{
			Package: "com.example.game", VersionName: "2.9.0", VersionCode: 26120900, UpdatedAt: "2026-12-17 12:46:08",
		},
		Parameters: &pb.EnvironmentParameters{
			DisplayWidth: 1080, DisplayHeight: 2340, DisplayDensity: 480,
			Stream:         &pb.StreamConfig{Codec: pb.Codec_CODEC_H264, BitRate: 8_000_000},
			GesturePath:    pb.GesturePath_GESTURE_PATH_SCRCPY,
			OffsetWindowNs: int64(time.Minute),
		},
	}
	require.True(t, proto.Equal(want, env), "got %v", env)
	require.Equal(t, pb.PhoneState_PHONE_STATE_IDLE, h.status().GetPhoneState(), "the call opens no phone session")
}

// An emulator can hide itself, so the kind comes from the start of the service.
func TestEnvironmentGivesThePlatformKindOfTheStart(t *testing.T) {
	for _, reported := range []bool{false, true} {
		h := newHarnessOn(t, "emulator")
		h.reader.phone = core.Phone{Emulator: reported}

		env, err := h.client.GetEnvironment(context.Background(), &pb.GetEnvironmentRequest{GamePackage: "com.example.game"})

		require.NoError(t, err)
		require.Equal(t, pb.PlatformKind_PLATFORM_KIND_EMULATOR, env.GetPlatform().GetKind())
	}
}

func TestEnvironmentRefusesAnEmulatorThatTheStartCallsAPhone(t *testing.T) {
	h := newHarnessOn(t, "phone")
	h.reader.phone = core.Phone{Emulator: true}

	_, err := h.client.GetEnvironment(context.Background(), &pb.GetEnvironmentRequest{GamePackage: "com.example.game"})

	require.Equal(t, codes.FailedPrecondition, status.Code(err))
	require.Contains(t, status.Convert(err).Message(), "--platform-kind")
}

func TestEnvironmentErrors(t *testing.T) {
	h := newHarness(t)
	for err, code := range map[error]codes.Code{
		fmt.Errorf("%w: x", core.ErrBadPackage): codes.InvalidArgument,
		fmt.Errorf("%w: x", core.ErrNoGame):     codes.NotFound,
		errors.New("device offline"):            codes.Unavailable,
	} {
		h.reader.err = err

		_, got := h.client.GetEnvironment(context.Background(), &pb.GetEnvironmentRequest{})

		require.Equal(t, code, status.Code(got))
		require.Contains(t, status.Convert(got).Message(), err.Error())
	}
}

func TestControlStream(t *testing.T) {
	h := newHarness(t)
	c, ev, err := h.open(context.Background(), "agent", pb.Codec_CODEC_H264)
	require.NoError(t, err)
	require.Equal(t, uint64(1), ev.GetRequestId())
	require.NotNil(t, ev.GetGranted())
	require.Equal(t, "agent", h.status().GetHolder().GetClientName())
	require.Equal(t, pb.PhoneState_PHONE_STATE_CONNECTING, h.status().GetPhoneState())

	l := h.connect()
	require.Equal(t, uint32(2340), h.status().GetScreenWidth())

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
	require.NotNil(t, h.status().GetHolder(), "a bad request keeps the control session")

	for _, dur := range []float64{math.NaN(), math.Inf(1), -0.5, 31} {
		ev, err = c.do(gestureReq(&pb.Gesture{Kind: &pb.Gesture_Swipe{Swipe: &pb.Swipe{
			Start: &pb.Point{X: 1, Y: 2}, End: &pb.Point{X: 3, Y: 4}, DurationS: dur}}}))
		require.NoError(t, err)
		require.Contains(t, ev.GetError().GetMessage(), "invalid swipe duration")
		require.NotNil(t, h.status().GetHolder(), "a bad swipe duration keeps the control session")
	}

	l.Send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("cfg|")})
	h.clock.Advance(100 * time.Millisecond)
	l.Send(link.Packet{Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("a|")})
	ev = c.next()
	require.Zero(t, ev.GetRequestId())
	require.True(t, ev.GetFrame().GetConfig())
	f := c.next().GetFrame()
	require.Equal(t, uint64(2), f.GetN())
	require.True(t, f.GetKeyframe())
	require.Equal(t, pb.Codec_CODEC_H264, f.GetCodec())
	require.Equal(t, uint32(2340), f.GetWidth())
	require.Equal(t, int64(5_000_000_000), f.GetDeviceCaptureNs())
	require.Equal(t, h.clock.Now(), f.GetHostReceiveNs())
	require.Equal(t, []byte("a|"), f.GetPayload())

	l.End()
	require.Equal(t, linktest.ErrLost.Error(), c.next().GetInterrupted().GetReason())
	require.NotNil(t, h.status().GetHolder(), "a lost phone keeps the control session")

	ev, err = c.do(&pb.ControlRequest{Op: &pb.ControlRequest_Release{Release: &pb.Release{}}})
	require.NoError(t, err)
	require.Equal(t, uint64(10), ev.GetRequestId())
	require.Equal(t, pb.ControlEndReason_CONTROL_END_REASON_RELEASED, ev.GetEnded().GetReason())
	_, err = c.st.Recv()
	require.ErrorIs(t, err, io.EOF)
	st := h.status()
	require.Nil(t, st.GetHolder())
	require.Equal(t, pb.PhoneState_PHONE_STATE_IDLE, st.GetPhoneState())
}

func TestControlEndIsSentOnTheStream(t *testing.T) {
	h := newHarness(t)
	c, _, err := h.open(context.Background(), "agent")
	require.NoError(t, err)
	r, err := h.client.ForceRelease(context.Background(), &pb.ForceReleaseRequest{Reason: "stuck"})
	require.NoError(t, err)
	require.True(t, r.GetReleased())
	require.Equal(t, "agent", r.GetPrevious().GetClientName())
	ev, err := c.st.Recv()
	require.NoError(t, err)
	require.Equal(t, pb.ControlEndReason_CONTROL_END_REASON_FORCED, ev.GetEnded().GetReason())
	_, err = c.st.Recv()
	require.ErrorIs(t, err, io.EOF)
}

func TestClosedControlStreamEndsControlSession(t *testing.T) {
	h := newHarness(t)
	ctx, cancel := context.WithCancel(context.Background())
	_, _, err := h.open(ctx, "agent")
	require.NoError(t, err)
	cancel()
	require.Eventually(t, func() bool { return h.status().GetHolder() == nil }, time.Second, time.Millisecond)
}

func TestBuildComesFromTheVCSSettings(t *testing.T) {
	info := &debug.BuildInfo{Settings: []debug.BuildSetting{
		{Key: "vcs", Value: "git"},
		{Key: "vcs.revision", Value: "04bc1db9a95702ba2a6f56e9746f5cba6b70a202"},
		{Key: "vcs.time", Value: "2026-12-17T11:40:07Z"},
		{Key: "vcs.modified", Value: "true"},
	}}

	b := buildPB(info, true)

	require.Equal(t, "04bc1db9a95702ba2a6f56e9746f5cba6b70a202", b.GetRevision())
	require.Equal(t, "2026-12-17T11:40:07Z", b.GetTime())
	require.True(t, b.GetModified())
}

func TestBuildIsEmptyWithoutBuildInfo(t *testing.T) {
	b := buildPB(nil, false)

	require.Empty(t, b.GetRevision())
	require.Empty(t, b.GetTime())
	require.False(t, b.GetModified())
}

func TestStatusGivesTheBuild(t *testing.T) {
	h := newHarness(t)

	require.NotNil(t, h.status().GetBuild())
}
