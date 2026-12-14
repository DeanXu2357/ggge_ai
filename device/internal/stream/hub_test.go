package stream_test

import (
	"testing"
	"time"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

func TestSubscribeBetweenConfigAndKeyframeGetsConfig(t *testing.T) {
	hub := stream.NewHub(time.Minute, 16)
	defer hub.Close()

	cfg := hub.Publish("h264", link.Packet{
		Config: true, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("cfg|"),
	})
	require.Equal(t, uint64(1), cfg.N)

	cached, lastN := hub.Cached()
	require.Empty(t, cached)
	require.Equal(t, uint64(1), lastN)

	sub, replay := hub.Subscribe()
	defer sub.Close()
	require.Len(t, replay, 1)
	require.Equal(t, uint64(1), replay[0].N)
	require.True(t, replay[0].Packet.Config)
	require.True(t, replay[0].Replay)
	require.Equal(t, []byte("cfg|"), replay[0].Packet.Payload)

	key := hub.Publish("h264", link.Packet{
		Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: 1_100_000_000, Payload: []byte("key|"),
	})
	require.Equal(t, uint64(2), key.N)

	var live *stream.Frame
	for live == nil {
		select {
		case it := <-sub.Items():
			if it.Frame != nil {
				live = it.Frame
			}
		case <-time.After(time.Second):
			t.Fatal("timed out waiting for live keyframe")
		}
	}
	require.Equal(t, uint64(2), live.N)
	require.True(t, live.Packet.Key)
	require.False(t, live.Replay)

	cached, lastN = hub.Cached()
	require.Equal(t, uint64(2), lastN)
	require.Len(t, cached, 2)
	require.Equal(t, uint64(1), cached[0].N)
	require.True(t, cached[0].Packet.Config)
	require.False(t, cached[0].Replay)
	require.Equal(t, uint64(2), cached[1].N)
	require.True(t, cached[1].Packet.Key)
	require.False(t, cached[1].Replay)
}

func TestKeyframeWithoutConfigDoesNotPanic(t *testing.T) {
	hub := stream.NewHub(time.Minute, 16)
	defer hub.Close()

	hub.Publish("h264", link.Packet{
		Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("key|"),
	})

	sub, replay := hub.Subscribe()
	defer sub.Close()
	require.Empty(t, replay)

	cached, lastN := hub.Cached()
	require.Empty(t, cached)
	require.Equal(t, uint64(1), lastN)
}
