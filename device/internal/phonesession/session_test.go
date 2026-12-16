package phonesession

import (
	"bytes"
	"context"
	"errors"
	"io"
	"log/slog"
	"testing"
	"testing/synctest"
	"time"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/link/linktest"
)

type harness struct {
	t     *testing.T
	clock *clock.Fake
	conn  *linktest.Connector
	ps    *Session
}

// newHarness must run inside a synctest bubble.
func newHarness(t *testing.T, buffer int, log *slog.Logger) *harness {
	t.Helper()
	if log == nil {
		log = slog.New(slog.NewTextHandler(io.Discard, nil))
	}
	c := clock.NewFake(1_000_000_000)
	conn := linktest.NewConnector()
	ps := New(conn, Config{
		Serial: "TEST", Codec: "h264", BitRate: 8_000_000,
		OffsetWindow: time.Minute, Buffer: buffer,
	}, c, log)
	t.Cleanup(ps.Close)
	return &harness{t: t, clock: c, conn: conn, ps: ps}
}

func (h *harness) open(name string) core.ControlSession {
	h.t.Helper()
	cs, err := h.ps.Open(name, 42, nil)
	require.NoError(h.t, err)
	h.t.Cleanup(cs.Close)
	return cs
}

// connect gives the next phone session to the connector, and waits until
// the session uses it.
func (h *harness) connect() *linktest.Link {
	l := linktest.NewLink(h.clock)
	h.conn.Links <- l
	synctest.Wait()
	return l
}

func next(t *testing.T, cs core.ControlSession) core.Event {
	t.Helper()
	select {
	case ev, ok := <-cs.Events():
		require.True(t, ok, "the control session ended")
		return ev
	case <-time.After(time.Second):
		t.Fatal("no event")
		return core.Event{}
	}
}

func ended(cs core.ControlSession) bool {
	select {
	case <-cs.Done():
		return true
	default:
		return false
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

func TestIdleServiceDoesNotConnect(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		synctest.Wait()
		st := h.ps.Status()
		require.Equal(t, "TEST", st.Serial)
		require.Equal(t, core.PhoneIdle, st.State)
		require.Nil(t, st.Holder)
		require.Zero(t, h.conn.Calls())
	})
}

func TestOpenConnectsAndStreamsFromConfig(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		synctest.Wait()
		require.Equal(t, 1, h.conn.Calls())
		st := h.ps.Status()
		require.Equal(t, core.PhoneConnecting, st.State)
		require.Equal(t, "agent", st.Holder.Name)
		require.Equal(t, uint32(42), st.Holder.PID)
		require.Equal(t, h.clock.Now(), st.Holder.SinceNs)

		l := h.connect()
		st = h.ps.Status()
		require.Equal(t, core.PhoneConnected, st.State)
		require.Equal(t, uint32(2340), st.Width, "the size comes from the phone session")

		gop(l, h.clock, 1)
		for i, want := range []struct{ config, key bool }{{true, false}, {false, true}, {false, false}} {
			f := next(t, cs).Frame
			require.Equal(t, uint64(i+1), f.N)
			require.Equal(t, "h264", f.Codec)
			require.Equal(t, want.config, f.Packet.Config, "frame %d", i)
			require.Equal(t, want.key, f.Packet.Key, "frame %d", i)
		}
		h.clock.Advance(100 * time.Millisecond)
		l.Send(link.Packet{PTSMicros: 5_200_000, Width: 2340, Height: 1080, ReceiveNs: h.clock.Now(), Payload: []byte("c|")})
		f := next(t, cs).Frame
		require.Equal(t, uint64(4), f.N)
		require.Equal(t, int64(5_200_000_000), f.DeviceCaptureNs)
		// Each packet arrived with the same latency, so the derived capture
		// time is the receive time.
		require.Equal(t, h.clock.Now(), f.HostCaptureNs)
		require.NotZero(t, h.ps.Status().Offset.UpdatedNs)
	})
}

func TestSecondClientIsRefusedAtOnce(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		h.open("agent")
		_, err := h.ps.Open("test script", 43, nil)
		var held *core.HeldError
		require.ErrorAs(t, err, &held)
		require.ErrorIs(t, err, core.ErrControlHeld)
		require.Equal(t, "agent", held.Holder.Name)
		require.Equal(t, uint32(42), held.Holder.PID)
	})
}

func TestOpenRefusesUnacceptedCodec(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		_, err := h.ps.Open("x", 1, []string{"h265"})
		require.ErrorIs(t, err, core.ErrCodecNotAccepted)
		require.Nil(t, h.ps.Status().Holder)

		cs, err := h.ps.Open("x", 1, []string{"h265", "h264"})
		require.NoError(t, err)
		cs.Close()
	})
}

func TestGestureWaitsForThePhone(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		type result struct {
			inj link.Injected
			err error
		}
		res := make(chan result, 1)
		go func() {
			inj, err := cs.Gesture(context.Background(), link.Tap{X: 100, Y: 200})
			res <- result{inj, err}
		}()
		synctest.Wait()
		require.Empty(t, res)

		l := h.connect()
		r := <-res
		require.NoError(t, r.err)
		require.Equal(t, h.clock.Now(), r.inj.SentNs)
		require.Equal(t, h.clock.Now()+1000, r.inj.DoneNs)
		require.Equal(t, []link.Gesture{link.Tap{X: 100, Y: 200}}, l.Gestures())
	})
}

func TestGestureFailsWhenNoPhoneComes(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		start := time.Now()
		_, err := cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
		require.ErrorIs(t, err, core.ErrPhoneNotConnected)
		require.Equal(t, gestureTimeout, time.Since(start))
		require.False(t, ended(cs), "the control session stays")
	})
}

func TestEndOfControlSessionClosesThePhoneSession(t *testing.T) {
	for _, tc := range []struct {
		name string
		end  func(*Session, core.ControlSession)
		want core.EndReason
	}{
		{"release", func(_ *Session, cs core.ControlSession) { cs.Release() }, core.EndReleased},
		{"close", func(_ *Session, cs core.ControlSession) { cs.Close() }, core.EndDisconnected},
		{"force", func(ps *Session, _ core.ControlSession) { ps.ForceRelease("stuck") }, core.EndForced},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				h := newHarness(t, 64, nil)
				cs := h.open("agent")
				l := h.connect()

				tc.end(h.ps, cs)
				require.Equal(t, tc.want, cs.Reason())
				_, err := cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
				require.ErrorIs(t, err, core.ErrControlEnded)
				_, ok := <-cs.Events()
				require.False(t, ok, "Events closes when the control session ends")

				synctest.Wait()
				require.True(t, l.Closed())
				st := h.ps.Status()
				require.Equal(t, core.PhoneIdle, st.State)
				require.Nil(t, st.Holder)
				require.Zero(t, st.Width)
				require.Empty(t, l.Gestures())
			})
		})
	}
}

func TestCloseIsIdempotentAndDoesNotDisturbNextHolder(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs1 := h.open("first")
		cs1.Close()
		require.Equal(t, core.EndDisconnected, cs1.Reason())

		h.open("second")
		cs1.Close()
		require.Equal(t, core.EndDisconnected, cs1.Release(), "the first cause stays")
		require.Equal(t, "second", h.ps.Status().Holder.Name)
	})
}

func TestForceReleaseWithoutHolder(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		_, ok := h.ps.ForceRelease("")
		require.False(t, ok)

		h.open("agent")
		prev, ok := h.ps.ForceRelease("stuck")
		require.True(t, ok)
		require.Equal(t, "agent", prev.Name)

		_, ok = h.ps.ForceRelease("")
		require.False(t, ok)
	})
}

func TestNextClientGetsANewPhoneSession(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs1 := h.open("first")
		l1 := h.connect()
		gop(l1, h.clock, 1)
		for range 3 {
			next(t, cs1)
		}
		cs1.Release()

		cs2 := h.open("second")
		synctest.Wait()
		require.True(t, l1.Closed(), "the old phone session closes before the next connect")
		require.Equal(t, 2, h.conn.Calls())
		require.Equal(t, core.PhoneConnecting, h.ps.Status().State)

		l2 := h.connect()
		gop(l2, h.clock, 0)
		f := next(t, cs2).Frame
		require.True(t, f.Packet.Config, "the stream starts at a config packet")
		require.Equal(t, uint64(4), f.N, "numbers continue")

		_, err := cs2.Gesture(context.Background(), link.Tap{X: 5, Y: 6})
		require.NoError(t, err)
		require.Equal(t, []link.Gesture{link.Tap{X: 5, Y: 6}}, l2.Gestures())
		require.Empty(t, l1.Gestures())
	})
}

func TestPhoneLostKeepsControlSession(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		l1 := h.connect()
		gop(l1, h.clock, 0)
		next(t, cs)
		next(t, cs)

		l1.End()
		require.Equal(t, linktest.ErrLost.Error(), next(t, cs).Interrupted)
		require.False(t, ended(cs))
		st := h.ps.Status()
		require.Equal(t, core.PhoneRetrying, st.State)
		require.Zero(t, st.Offset.UpdatedNs, "the offset estimate restarts")

		l2 := h.connect()
		require.Equal(t, core.PhoneConnected, h.ps.Status().State)
		gop(l2, h.clock, 0)
		f := next(t, cs).Frame
		require.True(t, f.Packet.Config)
		require.Equal(t, uint64(3), f.N, "numbers continue after a new phone session")

		_, err := cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
		require.NoError(t, err)
		require.Equal(t, []link.Gesture{link.Tap{X: 1, Y: 1}}, l2.Gestures())
	})
}

func TestConnectFailureRetries(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		h.conn.Errs <- errors.New("no device")
		synctest.Wait()
		require.Equal(t, core.PhoneRetrying, h.ps.Status().State)
		require.False(t, ended(cs))

		start := time.Now()
		h.connect()
		require.Equal(t, firstBackoff, time.Since(start))
		require.Equal(t, core.PhoneConnected, h.ps.Status().State)
	})
}

func TestSlowClientEndsWithOverflow(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 4, nil)
		cs := h.open("slow")
		l := h.connect()
		// The client reads nothing, so the fifth packet finds the buffer
		// full.
		gop(l, h.clock, 3)
		require.Equal(t, core.EndOverflow, cs.Reason())
		synctest.Wait()
		require.True(t, l.Closed())
		require.Nil(t, h.ps.Status().Holder)
	})
}

// endAndReconnect ends l, then gives the next link to Connect. It returns
// the next link and the time from the end of l to the next Connect.
func endAndReconnect(t *testing.T, h *harness, cs core.ControlSession, l *linktest.Link) (*linktest.Link, time.Duration) {
	t.Helper()
	l.End()
	require.NotEmpty(t, next(t, cs).Interrupted)
	ended := time.Now()
	next := h.connect()
	return next, time.Since(ended)
}

func TestRunWaitsLongerAfterEachShortLink(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		l := h.connect()

		l, delay := endAndReconnect(t, h, cs, l)
		require.Equal(t, firstBackoff, delay)
		l, delay = endAndReconnect(t, h, cs, l)
		require.Equal(t, 2*firstBackoff, delay)
		_, delay = endAndReconnect(t, h, cs, l)
		require.Equal(t, 4*firstBackoff, delay)
	})
}

func TestRunReconnectsAtOnceAfterHealthyLink(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		l := h.connect()
		l, delay := endAndReconnect(t, h, cs, l)
		require.Equal(t, firstBackoff, delay)

		time.Sleep(healthyLink)
		l, delay = endAndReconnect(t, h, cs, l)
		require.Zero(t, delay)
		_, delay = endAndReconnect(t, h, cs, l)
		require.Equal(t, firstBackoff, delay, "a healthy link resets the delay")
	})
}

func TestCloseStopsControlSession(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		h := newHarness(t, 64, nil)
		cs := h.open("agent")
		l := h.connect()

		h.ps.Close()
		h.ps.Close()
		require.Equal(t, core.EndStopped, cs.Reason())
		require.True(t, l.Closed())
		_, err := h.ps.Open("late", 1, nil)
		require.ErrorIs(t, err, core.ErrStopped)
	})
}

func TestCloseSendsNoInterruption(t *testing.T) {
	// Close and the last event race, so one run can pass by chance.
	for range 50 {
		c := clock.NewFake(1_000_000_000)
		lc := linktest.NewConnector()
		ps := New(lc, Config{Codec: "h264", Buffer: 64, OffsetWindow: time.Minute}, c, slog.New(slog.NewTextHandler(io.Discard, nil)))
		cs, err := ps.Open("agent", 1, nil)
		require.NoError(t, err)
		l := linktest.NewLink(c)
		lc.Links <- l
		l.Send(link.Packet{Config: true, Payload: []byte("cfg")})

		ps.Close()
		for ev := range cs.Events() {
			require.Empty(t, ev.Interrupted)
		}
	}
}

func TestCloseLogsNoWarning(t *testing.T) {
	for _, tc := range []struct {
		name      string
		connected bool
	}{
		{"while connecting", false},
		{"while connected", true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var buf bytes.Buffer
				h := newHarness(t, 64, slog.New(slog.NewTextHandler(&buf, nil)))
				h.open("agent")
				if tc.connected {
					h.connect()
				}
				synctest.Wait()

				h.ps.Close()
				require.NotContains(t, buf.String(), "level=WARN")
			})
		})
	}
}
