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
	require.Equal(t, 1, hub.ReplayLen())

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
	require.Equal(t, 2, hub.ReplayLen())

	select {
	case it := <-sub.Items():
		require.NotNil(t, it.Frame)
		require.Equal(t, uint64(2), it.Frame.N)
		require.True(t, it.Frame.Packet.Key)
		require.False(t, it.Frame.Replay)
	case <-time.After(time.Second):
		t.Fatal("timed out waiting for live keyframe")
	}
}

func TestKeyframeWithoutConfigDoesNotPanic(t *testing.T) {
	hub := stream.NewHub(time.Minute, 16)
	defer hub.Close()

	hub.Publish("h264", link.Packet{
		Key: true, PTSMicros: 5_000_000, Width: 2340, Height: 1080, ReceiveNs: 1_000_000_000, Payload: []byte("key|"),
	})
	require.Equal(t, 0, hub.ReplayLen())

	sub, replay := hub.Subscribe()
	defer sub.Close()
	require.Empty(t, replay)
}
