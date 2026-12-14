package phonesession

import (
	"bytes"
	"context"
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

func newTestClock() *clock.Fake {
	return clock.NewFake(1_000_000_000)
}

func discardLog() *slog.Logger {
	return slog.New(slog.NewTextHandler(io.Discard, nil))
}

func TestSessionAcquireStatusAndHeldError(t *testing.T) {
	c := newTestClock()
	l := linktest.NewLink(c)
	ps := newSession(c, discardLog())

	_, _, holder, connected := ps.Status()
	require.False(t, connected)
	require.Nil(t, holder)

	_, err := ps.Acquire("agent", 42)
	require.ErrorIs(t, err, core.ErrPhoneNotConnected)

	ps.setLink(l)
	w, h, holder, connected := ps.Status()
	require.True(t, connected)
	require.Equal(t, uint32(2340), w)
	require.Equal(t, uint32(1080), h)
	require.Nil(t, holder)

	cs, err := ps.Acquire("agent", 42)
	require.NoError(t, err)
	defer cs.Close()

	_, _, holder, connected = ps.Status()
	require.True(t, connected)
	require.NotNil(t, holder)
	require.Equal(t, "agent", holder.Name)
	require.Equal(t, uint32(42), holder.PID)
	require.Equal(t, c.Now(), holder.SinceNs)

	_, err = ps.Acquire("other", 43)
	var held *core.HeldError
	require.ErrorAs(t, err, &held)
	require.ErrorIs(t, err, core.ErrLeaseHeld)
	require.Equal(t, "agent", held.Holder.Name)
	require.Equal(t, uint32(42), held.Holder.PID)
}

func TestSessionGestureAndEndedError(t *testing.T) {
	c := newTestClock()
	l := linktest.NewLink(c)
	ps := newSession(c, discardLog())
	ps.setLink(l)

	cs, err := ps.Acquire("agent", 42)
	require.NoError(t, err)

	inj, err := cs.Gesture(context.Background(), link.Tap{X: 10, Y: 20})
	require.NoError(t, err)
	require.Equal(t, c.Now(), inj.SentNs)
	require.Equal(t, c.Now()+1000, inj.DoneNs)
	require.Equal(t, []link.Gesture{link.Tap{X: 10, Y: 20}}, l.Gestures())

	require.Equal(t, core.EndReleased, cs.Release())
	_, err = cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
	require.ErrorIs(t, err, core.ErrLeaseEnded)
}

func TestSessionCloseIsIdempotentAndDoesNotDisturbNextHolder(t *testing.T) {
	c := newTestClock()
	l := linktest.NewLink(c)
	ps := newSession(c, discardLog())
	ps.setLink(l)

	cs1, err := ps.Acquire("first", 1)
	require.NoError(t, err)
	cs1.Close()
	<-cs1.Done()
	require.Equal(t, core.EndDisconnected, cs1.Reason())

	cs2, err := ps.Acquire("second", 2)
	require.NoError(t, err)
	defer cs2.Close()

	// Closing cs1 again must not touch cs2.
	cs1.Close()
	_, _, holder, connected := ps.Status()
	require.True(t, connected)
	require.NotNil(t, holder)
	require.Equal(t, "second", holder.Name)
}

func TestSessionForceRelease(t *testing.T) {
	c := newTestClock()
	l := linktest.NewLink(c)
	ps := newSession(c, discardLog())

	_, ok := ps.ForceRelease()
	require.False(t, ok)

	ps.setLink(l)
	_, ok = ps.ForceRelease()
	require.False(t, ok)

	cs, err := ps.Acquire("agent", 42)
	require.NoError(t, err)
	prev, ok := ps.ForceRelease()
	require.True(t, ok)
	require.Equal(t, "agent", prev.Name)

	<-cs.Done()
	require.Equal(t, core.EndForced, cs.Reason())
	_, err = cs.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
	require.ErrorIs(t, err, core.ErrLeaseEnded)

	_, ok = ps.ForceRelease()
	require.False(t, ok)
}

func TestEndReasonString(t *testing.T) {
	require.Equal(t, "released", core.EndReleased.String())
	require.Equal(t, "forced", core.EndForced.String())
	require.Equal(t, "device_lost", core.EndDeviceLost.String())
	require.Equal(t, "disconnected", core.EndDisconnected.String())
	require.Equal(t, "unknown", core.EndReason(99).String())
}

func nextEvent(t *testing.T, ch <-chan core.PhoneEvent) core.PhoneEvent {
	t.Helper()
	select {
	case ev, ok := <-ch:
		require.True(t, ok, "events channel closed unexpectedly")
		return ev
	case <-time.After(time.Second):
		t.Fatal("timed out waiting for phone event")
		return core.PhoneEvent{}
	}
}

func TestRunConnectsPublishesClearsAndReconnects(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		c := newTestClock()
		lc := linktest.NewConnector()
		ps := New(lc, c, discardLog())
		t.Cleanup(ps.Close)

		l1 := linktest.NewLink(c)
		lc.Links <- l1
		require.Eventually(t, func() bool {
			_, _, _, connected := ps.Status()
			return connected
		}, time.Second, time.Millisecond)

		cs1, err := ps.Acquire("agent1", 42)
		require.NoError(t, err)

		l1.Send(link.Packet{Config: true, Width: 2340, Height: 1080, ReceiveNs: c.Now(), Payload: []byte("cfg1")})
		ev1 := nextEvent(t, ps.Events())
		require.Equal(t, "h264", ev1.Codec)
		require.NotNil(t, ev1.Packet)
		require.Equal(t, []byte("cfg1"), ev1.Packet.Payload)

		l1.End()
		<-cs1.Done()
		require.Equal(t, core.EndDeviceLost, cs1.Reason())
		ev2 := nextEvent(t, ps.Events())
		require.Nil(t, ev2.Packet)
		require.Equal(t, linktest.ErrLost.Error(), ev2.Interrupted)
		require.Eventually(t, func() bool {
			_, _, _, connected := ps.Status()
			return !connected
		}, time.Second, time.Millisecond)

		_, err = ps.Acquire("nobody", 1)
		require.ErrorIs(t, err, core.ErrPhoneNotConnected)

		l2 := linktest.NewLink(c)
		lc.Links <- l2
		require.Eventually(t, func() bool {
			_, _, _, connected := ps.Status()
			return connected
		}, time.Second, time.Millisecond)

		// Stale control session from l1 cannot inject into reconnected l2.
		_, err = cs1.Gesture(context.Background(), link.Tap{X: 1, Y: 1})
		require.ErrorIs(t, err, core.ErrLeaseEnded)
		require.Empty(t, l2.Gestures())

		cs2, err := ps.Acquire("agent2", 43)
		require.NoError(t, err)
		defer cs2.Close()
		_, err = cs2.Gesture(context.Background(), link.Tap{X: 50, Y: 60})
		require.NoError(t, err)
		require.Equal(t, []link.Gesture{link.Tap{X: 50, Y: 60}}, l2.Gestures())

		ps.Close()
		ps.Close()
		_, ok := <-ps.Events()
		require.False(t, ok, "Events channel must close when Close returns")
	})
}

func TestRunInterruptsBeforePacketsOfNextLink(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		c := newTestClock()
		lc := linktest.NewConnector()
		ps := New(lc, c, discardLog())
		defer ps.Close()

		l1 := linktest.NewLink(c)
		lc.Links <- l1
		l1.End()
		l2 := linktest.NewLink(c)
		lc.Links <- l2
		l2.Send(link.Packet{Config: true, Payload: []byte("cfg2")})

		require.Equal(t, linktest.ErrLost.Error(), nextEvent(t, ps.Events()).Interrupted)
		require.Equal(t, []byte("cfg2"), nextEvent(t, ps.Events()).Packet.Payload)
	})
}

// endAndReconnect ends l, then gives the next link to Connect. It returns
// the next link and the time from the end of l to the next Connect.
func endAndReconnect(t *testing.T, ps *Session, lc *linktest.Connector, l *linktest.Link) (*linktest.Link, time.Duration) {
	t.Helper()
	l.End()
	require.NotEmpty(t, nextEvent(t, ps.Events()).Interrupted)
	ended := time.Now()
	next := linktest.NewLink(newTestClock())
	lc.Links <- next
	return next, time.Since(ended)
}

func TestRunWaitsLongerAfterEachShortLink(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		lc := linktest.NewConnector()
		ps := New(lc, newTestClock(), discardLog())
		defer ps.Close()
		l := linktest.NewLink(newTestClock())
		lc.Links <- l

		l, delay := endAndReconnect(t, ps, lc, l)
		require.Equal(t, firstBackoff, delay)
		l, delay = endAndReconnect(t, ps, lc, l)
		require.Equal(t, 2*firstBackoff, delay)
		_, delay = endAndReconnect(t, ps, lc, l)
		require.Equal(t, 4*firstBackoff, delay)
	})
}

func TestRunReconnectsAtOnceAfterHealthyLink(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		lc := linktest.NewConnector()
		ps := New(lc, newTestClock(), discardLog())
		defer ps.Close()
		l := linktest.NewLink(newTestClock())
		lc.Links <- l
		l, delay := endAndReconnect(t, ps, lc, l)
		require.Equal(t, firstBackoff, delay)

		time.Sleep(healthyLink)
		l, delay = endAndReconnect(t, ps, lc, l)
		require.Zero(t, delay)
		_, delay = endAndReconnect(t, ps, lc, l)
		require.Equal(t, firstBackoff, delay, "a healthy link resets the delay")
	})
}

func TestCloseSendsNoInterruption(t *testing.T) {
	// Close and the last event race, so one run can pass by chance.
	for range 50 {
		c := newTestClock()
		lc := linktest.NewConnector()
		ps := New(lc, c, discardLog())
		l := linktest.NewLink(c)
		lc.Links <- l
		l.Send(link.Packet{Config: true, Payload: []byte("cfg")})

		ps.Close()
		for ev := range ps.Events() {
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
				c := newTestClock()
				lc := linktest.NewConnector()
				var buf bytes.Buffer
				ps := New(lc, c, slog.New(slog.NewTextHandler(&buf, nil)))
				if tc.connected {
					lc.Links <- linktest.NewLink(c)
				}
				synctest.Wait()

				ps.Close()
				require.NotContains(t, buf.String(), "level=WARN")
			})
		})
	}
}
