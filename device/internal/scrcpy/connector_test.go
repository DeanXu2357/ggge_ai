package scrcpy

import (
	"bytes"
	"context"
	"encoding/binary"
	"io"
	"log/slog"
	"net"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/adb"
	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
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

func writeFakeADB(t *testing.T, shellBody string) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "adb")
	script := "#!/bin/sh\nset -eu\nif [ \"${1:-}\" = \"-s\" ]; then\n\tshift 2\nfi\ncase \"${1:-}\" in\nshell)\n\t" +
		shellBody +
		"\n\t;;\nforward)\n\texit 0\n\t;;\n*)\n\texit 1\n\t;;\nesac\n"
	require.NoError(t, os.WriteFile(path, []byte(script), 0o755))
	return path
}

func listenLocal(t *testing.T) (net.Listener, string) {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	require.NoError(t, err)
	t.Cleanup(func() { _ = ln.Close() })
	_, port, err := net.SplitHostPort(ln.Addr().String())
	require.NoError(t, err)
	return ln, port
}

func newTestSession(t *testing.T, adbPath, port string, log *slog.Logger, clk clock.Clock) *session {
	t.Helper()
	return &session{
		cfg: Config{
			Adb:     adb.Runner{Path: adbPath, Serial: "TEST"},
			Clock:   clk,
			Codec:   "h264",
			BitRate: 8_000_000,
			Log:     log,
		},
		port:    port,
		packets: make(chan link.Packet, 256),
		done:    make(chan struct{}),
	}
}

func TestStartCancelsCodecReadAndReapsServer(t *testing.T) {
	ln, port := listenLocal(t)
	inCodecRead := make(chan struct{})
	go func() {
		v, err := ln.Accept()
		if err != nil {
			return
		}
		defer v.Close()
		_, _ = v.Write([]byte{0})

		c, err := ln.Accept()
		if err != nil {
			return
		}
		defer c.Close()
		close(inCodecRead)

		_, _ = io.Copy(io.Discard, v)
	}()

	adbPath := writeFakeADB(t, "exec sleep 60")
	clk := clock.NewFake(1_000_000_000)
	s := newTestSession(t, adbPath, port, slog.New(slog.NewTextHandler(io.Discard, nil)), clk)

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()

	errCh := make(chan error, 1)
	go func() { errCh <- s.start(ctx, "00000001") }()

	select {
	case <-inCodecRead:
	case <-time.After(time.Second):
		t.Fatal("timed out waiting for handshake to reach codec read")
	}
	cancel()

	select {
	case err := <-errCh:
		require.ErrorIs(t, err, context.Canceled)
	case <-time.After(time.Second):
		t.Fatal("start did not return promptly after cancel")
	}

	require.NoError(t, s.Close())
	require.NotNil(t, s.server)
	require.NotNil(t, s.server.ProcessState)
}

func TestStartReturnsPromptlyWhenServerExitsEarly(t *testing.T) {
	ln, port := listenLocal(t)
	stopAccept := make(chan struct{})
	t.Cleanup(func() { close(stopAccept) })
	go func() {
		v, err := ln.Accept()
		if err != nil {
			return
		}
		defer v.Close()
		// Intentionally withhold the dummy byte so dialFirst stalls until server exit aborts it.
		<-stopAccept
	}()

	var logBuf syncBuffer
	adbPath := writeFakeADB(t, "echo \"server boom\"\n\texit 1")
	clk := clock.NewFake(1_000_000_000)
	s := newTestSession(t, adbPath, port, slog.New(slog.NewTextHandler(&logBuf, nil)), clk)

	errCh := make(chan error, 1)
	go func() { errCh <- s.start(context.Background(), "00000001") }()

	select {
	case err := <-errCh:
		require.ErrorContains(t, err, "scrcpy-server ended")
	case <-time.After(time.Second):
		t.Fatal("start did not return promptly after server exit")
	}

	require.NoError(t, s.Close())
	require.Contains(t, logBuf.String(), "server boom")
	require.NotNil(t, s.server)
	require.NotNil(t, s.server.ProcessState)
}

func TestStartAndCloseCleanlyReapsServer(t *testing.T) {
	ln, port := listenLocal(t)
	stopConn := make(chan struct{})
	var closeOnce sync.Once
	stopServer := func() { closeOnce.Do(func() { close(stopConn) }) }
	t.Cleanup(stopServer)

	go func() {
		v, err := ln.Accept()
		if err != nil {
			return
		}
		defer v.Close()
		if _, err := v.Write([]byte{0}); err != nil {
			return
		}

		c, err := ln.Accept()
		if err != nil {
			return
		}
		defer c.Close()
		go func() { _, _ = io.Copy(io.Discard, c) }()

		var id [4]byte
		binary.BigEndian.PutUint32(id[:], codecH264)
		if _, err := v.Write(id[:]); err != nil {
			return
		}

		var hdr [12]byte
		hdr[0] = 0x80
		binary.BigEndian.PutUint32(hdr[4:8], 2340)
		binary.BigEndian.PutUint32(hdr[8:12], 1080)
		if _, err := v.Write(hdr[:]); err != nil {
			return
		}

		var pktHdr [12]byte
		binary.BigEndian.PutUint64(pktHdr[:8], flagConfig)
		binary.BigEndian.PutUint32(pktHdr[8:12], 3)
		if _, err := v.Write(pktHdr[:]); err != nil {
			return
		}
		if _, err := v.Write([]byte("cfg")); err != nil {
			return
		}

		<-stopConn
	}()

	adbPath := writeFakeADB(t, "exec sleep 60")
	clk := clock.NewFake(1_000_000_000)
	s := newTestSession(t, adbPath, port, slog.New(slog.NewTextHandler(io.Discard, nil)), clk)

	require.NoError(t, s.start(context.Background(), "00000001"))
	require.Equal(t, "h264", s.Codec())
	w, h := s.Size()
	require.Equal(t, uint32(2340), w, "start reads the first session header")
	require.Equal(t, uint32(1080), h)

	select {
	case pkt, ok := <-s.Packets():
		require.True(t, ok)
		require.True(t, pkt.Config)
		require.Equal(t, uint32(2340), pkt.Width)
		require.Equal(t, uint32(1080), pkt.Height)
		require.Equal(t, []byte("cfg"), pkt.Payload)
	case <-time.After(time.Second):
		t.Fatal("timed out waiting for config packet")
	}

	stopServer()
	require.NoError(t, s.Close())

	timeout := time.After(time.Second)
	for {
		select {
		case _, ok := <-s.Packets():
			if !ok {
				require.NotNil(t, s.server)
				require.NotNil(t, s.server.ProcessState)
				return
			}
		case <-timeout:
			t.Fatal("timed out waiting for Packets channel to close")
		}
	}
}

func TestStartRefusesStreamWithoutSessionHeader(t *testing.T) {
	ln, port := listenLocal(t)
	stopConn := make(chan struct{})
	t.Cleanup(func() { close(stopConn) })
	go func() {
		v, err := ln.Accept()
		if err != nil {
			return
		}
		defer v.Close()
		_, _ = v.Write([]byte{0})
		c, err := ln.Accept()
		if err != nil {
			return
		}
		defer c.Close()

		var b [16]byte
		binary.BigEndian.PutUint32(b[:4], codecH264)
		binary.BigEndian.PutUint64(b[4:12], flagConfig)
		binary.BigEndian.PutUint32(b[12:16], 3)
		_, _ = v.Write(b[:])
		<-stopConn
	}()

	adbPath := writeFakeADB(t, "exec sleep 60")
	s := newTestSession(t, adbPath, port, slog.New(slog.NewTextHandler(io.Discard, nil)), clock.NewFake(1_000_000_000))
	err := s.start(context.Background(), "00000001")
	require.ErrorContains(t, err, "not a session header")
	require.NoError(t, s.Close())
}
