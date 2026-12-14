package stream_test

import (
	"bytes"
	"io"
	"log/slog"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

type syncBuffer struct {
	mu  sync.Mutex
	buf bytes.Buffer
}

func (b *syncBuffer) Write(p []byte) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.buf.Write(p)
}

func (b *syncBuffer) String() string {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.buf.String()
}

func discardLog() *slog.Logger {
	return slog.New(slog.NewTextHandler(io.Discard, nil))
}

func newTestHub(bufSize int, log *slog.Logger) (*stream.Hub, chan core.PhoneEvent, func()) {
	src := make(chan core.PhoneEvent, 16)
	hub := stream.NewHub(src, time.Minute, bufSize, log)
	var once sync.Once
	return hub, src, func() { once.Do(func() { close(src) }) }
}

func nextEvent(t *testing.T, ch <-chan core.Event) core.Event {
	t.Helper()
	select {
	case ev, ok := <-ch:
		require.True(t, ok, "events channel closed unexpectedly")
		return ev
	case <-time.After(time.Second):
		t.Fatal("timed out waiting for stream event")
		return core.Event{}
	}
}

func TestSubscribeBetweenConfigAndKeyframeGetsConfig(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		hub, src, closeSrc := newTestHub(16, discardLog())
		defer closeSrc()

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Config: true, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("cfg|"),
			},
		}
		synctest.Wait()
		require.Equal(t, 1, hub.ReplayLen())

		sub := hub.Subscribe()
		defer sub.Close()
		ev1 := nextEvent(t, sub.Events())
		require.NotNil(t, ev1.Frame)
		require.Equal(t, uint64(1), ev1.Frame.N)
		require.True(t, ev1.Frame.Packet.Config)
		require.True(t, ev1.Frame.Replay)
		require.Equal(t, []byte("cfg|"), ev1.Frame.Packet.Payload)

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: 1_100_000_000, Payload: []byte("key|"),
			},
		}
		ev2 := nextEvent(t, sub.Events())
		require.NotNil(t, ev2.Frame)
		require.Equal(t, uint64(2), ev2.Frame.N)
		require.True(t, ev2.Frame.Packet.Key)
		require.False(t, ev2.Frame.Replay)
		synctest.Wait()
		require.Equal(t, 2, hub.ReplayLen())
	})
}

func TestKeyframeWithoutConfigDoesNotPanic(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		hub, src, closeSrc := newTestHub(16, discardLog())
		defer closeSrc()

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("key|"),
			},
		}
		synctest.Wait()
		require.Equal(t, 0, hub.ReplayLen())

		sub := hub.Subscribe()
		defer sub.Close()
		select {
		case ev := <-sub.Events():
			t.Fatalf("expected no replay without config, got %+v", ev)
		default:
		}
	})
}

func TestSubscriptionCloseStopsDeliveryAndClosesChannel(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		hub, src, closeSrc := newTestHub(16, discardLog())
		defer closeSrc()

		s1 := hub.Subscribe()
		s2 := hub.Subscribe()
		defer s2.Close()
		require.NotEqual(t, s1.ID(), s2.ID())

		s1.Close()
		s1.Close()
		<-s1.Done()
		_, ok := <-s1.Events()
		require.False(t, ok)
		require.NoError(t, s1.Err())

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Config: true, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("ok"),
			},
		}
		ev := nextEvent(t, s2.Events())
		require.NotNil(t, ev.Frame)
		require.Equal(t, uint64(1), ev.Frame.N)
		require.Equal(t, []byte("ok"), ev.Frame.Packet.Payload)
	})
}

func TestOverflowDropsSlowSubscriberAndKeepsOthers(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		hub, src, closeSrc := newTestHub(2, discardLog())
		defer closeSrc()

		slow := hub.Subscribe()
		fast := hub.Subscribe()
		defer fast.Close()

		for i := range 3 {
			src <- core.PhoneEvent{
				Codec: "h264",
				Packet: &link.Packet{
					Key: i == 0, PTSMicros: int64(1_000_000 + i*100_000), Width: 2340, Height: 1080,
					ReceiveNs: int64(1_000_000_000 + i*100_000_000), Payload: []byte{byte('a' + i)},
				},
			}
			require.Equal(t, uint64(i+1), nextEvent(t, fast.Events()).Frame.N)
		}

		synctest.Wait()
		select {
		case <-slow.Done():
		default:
			t.Fatal("slow subscriber was not dropped on overflow")
		}
		require.ErrorIs(t, slow.Err(), core.ErrOverflow)
		slow.Close()
		require.ErrorIs(t, slow.Err(), core.ErrOverflow)

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				PTSMicros: 2_000_000, Width: 2340, Height: 1080, ReceiveNs: 2_000_000_000, Payload: []byte("d"),
			},
		}
		require.Equal(t, uint64(4), nextEvent(t, fast.Events()).Frame.N)
	})
}

func TestClosingSourceCascadesToSubscribers(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		hub, _, closeSrc := newTestHub(4, discardLog())

		s1 := hub.Subscribe()
		closeSrc()

		<-s1.Done()
		_, ok := <-s1.Events()
		require.False(t, ok)
		require.NoError(t, s1.Err())

		s2 := hub.Subscribe()
		defer s2.Close()
		<-s2.Done()
		_, ok = <-s2.Events()
		require.False(t, ok)
		require.NoError(t, s2.Err())
	})
}

func TestGOPExceedingCacheLimitLogsWarnAndClearsCache(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var logBuf syncBuffer
		hub, src, closeSrc := newTestHub(16, slog.New(slog.NewTextHandler(&logBuf, nil)))
		defer closeSrc()

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Config: true, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("cfg"),
			},
		}
		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Key: true, PTSMicros: 1_000_000, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("k1"),
			},
		}
		for i := range 4095 {
			src <- core.PhoneEvent{
				Codec: "h264",
				Packet: &link.Packet{
					PTSMicros: int64(1_000_000 + (i+1)*1000), Width: 2340, Height: 1080,
					ReceiveNs: int64(1_000_000_000 + (i+1)*1_000_000), Payload: []byte("p"),
				},
			}
		}
		synctest.Wait()
		require.Equal(t, 4097, hub.ReplayLen())
		require.NotContains(t, logBuf.String(), "level=WARN")

		for i := range 2 {
			src <- core.PhoneEvent{
				Codec: "h264",
				Packet: &link.Packet{
					PTSMicros: int64(6_000_000 + i*1000), Width: 2340, Height: 1080,
					ReceiveNs: int64(6_000_000_000 + i*1_000_000), Payload: []byte("over"),
				},
			}
		}
		synctest.Wait()
		require.Equal(t, 1, hub.ReplayLen())
		require.Equal(t, 1, strings.Count(logBuf.String(), "level=WARN"))

		src <- core.PhoneEvent{
			Codec: "h264",
			Packet: &link.Packet{
				Key: true, PTSMicros: 7_000_000, Width: 2340, Height: 1080, ReceiveNs: 7_000_000_000, Payload: []byte("k2"),
			},
		}
		synctest.Wait()
		require.Equal(t, 2, hub.ReplayLen())
	})
}
