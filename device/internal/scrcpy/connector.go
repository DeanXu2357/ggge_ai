package scrcpy

import (
	"bufio"
	"context"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"math/rand/v2"
	"net"
	"os/exec"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/adb"
	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const (
	remoteJar      = "/data/local/tmp/scrcpy-server.jar"
	adbTimeout     = 15 * time.Second
	connectTimeout = 10 * time.Second
	tapHold        = 50 * time.Millisecond
	swipeStep      = 16 * time.Millisecond
)

type Config struct {
	Adb        adb.Runner
	Clock      clock.Clock
	ServerPath string // the scrcpy-server file on the host
	Codec      string // "h264" or "h265"
	BitRate    int
	MaxSize    int
	// AdbInput sends gestures with 'adb shell input' instead of the scrcpy
	// control socket.
	AdbInput bool
	Log      *slog.Logger
}

type Connector struct{ Config }

func NewConnector(c Config) *Connector { return &Connector{c} }

func (c *Connector) Connect(ctx context.Context) (link.Link, error) {
	if _, err := c.Adb.Run(ctx, adbTimeout, "push", c.ServerPath, remoteJar); err != nil {
		return nil, err
	}
	scid := fmt.Sprintf("%08x", rand.Uint32()&0x7fffffff)
	out, err := c.Adb.Run(ctx, adbTimeout, "forward", "tcp:0", "localabstract:scrcpy_"+scid)
	if err != nil {
		return nil, err
	}
	port := strings.TrimSpace(string(out))
	if _, err := strconv.Atoi(port); err != nil {
		return nil, fmt.Errorf("adb forward gave no port: %q", out)
	}
	s := &session{cfg: c.Config, port: port, packets: make(chan link.Packet, 256), done: make(chan struct{})}
	if err := s.start(ctx, scid); err != nil {
		s.Close()
		return nil, err
	}
	return s, nil
}

type session struct {
	cfg        Config
	port       string
	server     *exec.Cmd
	serverDone chan struct{}
	serverErr  error
	video      net.Conn
	control    net.Conn
	codec      string
	packets    chan link.Packet
	done       chan struct{}

	mu            sync.Mutex
	width, height uint32
	err           error
	closeOnce     sync.Once
	writeMu       sync.Mutex
}

func (s *session) start(ctx context.Context, scid string) error {
	args := []string{
		"shell", "CLASSPATH=" + remoteJar, "app_process", "/", "com.genymobile.scrcpy.Server", ServerVersion,
		"scid=" + scid, "log_level=info", "tunnel_forward=true", "audio=false", "control=true",
		"cleanup=true", "send_device_meta=false", "send_dummy_byte=true", "clipboard_autosync=false",
		"video_codec=" + s.cfg.Codec,
		"video_bit_rate=" + strconv.Itoa(s.cfg.BitRate),
		"max_size=" + strconv.Itoa(s.cfg.MaxSize),
	}
	cmd, _ := s.cfg.Adb.Start(args...)
	out, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	cmd.Stderr = cmd.Stdout
	if err := cmd.Start(); err != nil {
		return err
	}
	s.server = cmd
	s.serverDone = make(chan struct{})
	go func() {
		defer close(s.serverDone)
		s.logServer(out)
		s.serverErr = cmd.Wait()
	}()

	startCtx, cancelStart := context.WithCancel(ctx)
	defer cancelStart()
	go func() {
		select {
		case <-s.serverDone:
			cancelStart()
		case <-startCtx.Done():
		}
	}()

	video, err := s.dialFirst(startCtx)
	if err != nil {
		return s.startErr(ctx, err)
	}
	s.video = video
	control, err := (&net.Dialer{Timeout: connectTimeout}).DialContext(startCtx, "tcp", "127.0.0.1:"+s.port)
	if err != nil {
		return s.startErr(ctx, fmt.Errorf("connect the control socket: %w", err))
	}
	s.control = control

	r := bufio.NewReaderSize(s.video, 1<<20)
	if err := s.readStart(startCtx, func() error { return s.readStreamStart(r) }); err != nil {
		return s.startErr(ctx, err)
	}
	go s.readVideo(r)
	// The phone sends device messages (for example the clipboard) on the
	// control socket. Nothing uses them, but a full socket buffer blocks the
	// phone side, so read them.
	go func() { _, _ = io.Copy(io.Discard, s.control) }()
	go func() {
		<-s.serverDone
		s.fail(fmt.Errorf("scrcpy-server ended: %v", s.serverErr))
	}()
	return nil
}

func (s *session) startErr(ctx context.Context, err error) error {
	if ctx.Err() != nil {
		return ctx.Err()
	}
	select {
	case <-s.serverDone:
		return fmt.Errorf("scrcpy-server ended: %v", s.serverErr)
	default:
		return err
	}
}

// readStart runs read under connectTimeout, and closes the video socket
// when ctx ends, so that read returns.
func (s *session) readStart(ctx context.Context, read func() error) error {
	_ = s.video.SetReadDeadline(time.Now().Add(connectTimeout))
	stop := context.AfterFunc(ctx, func() { _ = s.video.Close() })
	err := read()
	if !stop() {
		return ctx.Err()
	}
	if err != nil {
		return err
	}
	_ = s.video.SetReadDeadline(time.Time{})
	return nil
}

// readStreamStart reads the codec id and the first session header, so that
// Size is known when Connect returns.
func (s *session) readStreamStart(r *bufio.Reader) error {
	var id [4]byte
	if _, err := io.ReadFull(r, id[:]); err != nil {
		return fmt.Errorf("read the codec id: %w", err)
	}
	codec, err := codecName(binary.BigEndian.Uint32(id[:]))
	if err != nil {
		return err
	}
	h, err := readHeader(r)
	if err != nil {
		return fmt.Errorf("read the session header: %w", err)
	}
	if !h.session {
		return errors.New("the first header of the video socket is not a session header")
	}
	s.mu.Lock()
	s.codec, s.width, s.height = codec, h.width, h.height
	s.mu.Unlock()
	return nil
}

// dialFirst connects the video socket. With an adb forward tunnel, a connect
// succeeds before the server listens, so only the dummy byte shows that the
// server accepted the socket.
func (s *session) dialFirst(ctx context.Context) (net.Conn, error) {
	deadline := time.Now().Add(connectTimeout)
	dialer := net.Dialer{Timeout: time.Second}
	for {
		conn, err := dialer.DialContext(ctx, "tcp", "127.0.0.1:"+s.port)
		if err == nil {
			rd := time.Now().Add(2 * time.Second)
			if rd.After(deadline) {
				rd = deadline
			}
			_ = conn.SetReadDeadline(rd)
			stop := context.AfterFunc(ctx, func() { _ = conn.Close() })
			var b [1]byte
			_, err = io.ReadFull(conn, b[:])
			if !stop() {
				conn.Close()
				return nil, ctx.Err()
			}
			if err == nil {
				_ = conn.SetReadDeadline(time.Time{})
				return conn, nil
			}
			conn.Close()
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		if time.Now().After(deadline) {
			return nil, fmt.Errorf("connect the video socket: %w", err)
		}
		t := time.NewTimer(100 * time.Millisecond)
		select {
		case <-ctx.Done():
			t.Stop()
			return nil, ctx.Err()
		case <-t.C:
		}
	}
}

func (s *session) logServer(r io.Reader) {
	sc := bufio.NewScanner(r)
	for sc.Scan() {
		s.cfg.Log.Info("scrcpy-server", "line", sc.Text())
	}
}

func (s *session) readVideo(r *bufio.Reader) {
	defer close(s.packets)
	for {
		h, err := readHeader(r)
		if err != nil {
			s.fail(fmt.Errorf("read the video socket: %w", err))
			return
		}
		if h.session {
			s.mu.Lock()
			s.width, s.height = h.width, h.height
			s.mu.Unlock()
			continue
		}
		payload := make([]byte, h.size)
		if _, err := io.ReadFull(r, payload); err != nil {
			s.fail(fmt.Errorf("read a packet: %w", err))
			return
		}
		now := s.cfg.Clock.Now()
		s.mu.Lock()
		w, ht := s.width, s.height
		s.mu.Unlock()
		p := link.Packet{Config: h.config, Key: h.key, PTSMicros: h.pts, Width: w, Height: ht, ReceiveNs: now, Payload: payload}
		select {
		case s.packets <- p:
		case <-s.done:
			return
		}
	}
}

func (s *session) fail(err error) {
	s.mu.Lock()
	if s.err == nil {
		s.err = err
	}
	s.mu.Unlock()
	s.Close()
}

func (s *session) Codec() string               { return s.codec }
func (s *session) Packets() <-chan link.Packet { return s.packets }

func (s *session) Size() (uint32, uint32) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.width, s.height
}

func (s *session) Err() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.err
}

func (s *session) Close() error {
	s.closeOnce.Do(func() {
		close(s.done)
		if s.video != nil {
			s.video.Close()
		}
		if s.control != nil {
			s.control.Close()
		}
		if s.server != nil {
			select {
			case <-s.serverDone:
			default:
				if s.server.Process != nil {
					_ = s.server.Process.Kill()
				}
				<-s.serverDone
			}
		}
		ctx, cancel := context.WithTimeout(context.Background(), adbTimeout)
		defer cancel()
		_, _ = s.cfg.Adb.Run(ctx, adbTimeout, "forward", "--remove", "tcp:"+s.port)
	})
	return nil
}

func (s *session) Inject(ctx context.Context, g link.Gesture) (link.Injected, error) {
	if s.cfg.AdbInput {
		return adb.InputInjector{Runner: s.cfg.Adb, Clock: s.cfg.Clock}.Inject(ctx, g)
	}
	s.mu.Lock()
	w, h := uint16(s.width), uint16(s.height)
	s.mu.Unlock()
	if w == 0 || h == 0 {
		return link.Injected{}, errors.New("no video size yet")
	}
	s.writeMu.Lock()
	defer s.writeMu.Unlock()
	sent := s.cfg.Clock.Now()
	var err error
	switch g := g.(type) {
	case link.Tap:
		err = s.write(touchMessage(actionDown, g.X, g.Y, w, h))
		if err == nil {
			err = sleep(ctx, tapHold)
		}
		// Send the up event also after a cancel, so that no touch stays down.
		if uerr := s.write(touchMessage(actionUp, g.X, g.Y, w, h)); err == nil {
			err = uerr
		}
	case link.Swipe:
		err = s.swipe(ctx, g, w, h)
	case link.Key:
		err = s.write(keyMessage(actionDown, g.Code))
		if err == nil {
			err = s.write(keyMessage(actionUp, g.Code))
		}
	default:
		err = fmt.Errorf("unknown gesture %T", g)
	}
	return link.Injected{SentNs: sent, DoneNs: s.cfg.Clock.Now()}, err
}

func (s *session) swipe(ctx context.Context, g link.Swipe, w, h uint16) error {
	if err := s.write(touchMessage(actionDown, g.X1, g.Y1, w, h)); err != nil {
		return err
	}
	x, y := g.X1, g.Y1
	steps := int(g.Duration / swipeStep)
	var err error
	for i := 1; i <= steps && err == nil; i++ {
		if err = sleep(ctx, swipeStep); err != nil {
			break
		}
		f := float64(i) / float64(steps)
		x = g.X1 + int32(f*float64(g.X2-g.X1))
		y = g.Y1 + int32(f*float64(g.Y2-g.Y1))
		err = s.write(touchMessage(actionMove, x, y, w, h))
	}
	if err == nil && (x != g.X2 || y != g.Y2) {
		x, y = g.X2, g.Y2
		err = s.write(touchMessage(actionMove, x, y, w, h))
	}
	if uerr := s.write(touchMessage(actionUp, x, y, w, h)); err == nil {
		err = uerr
	}
	return err
}

func (s *session) write(b []byte) error {
	_ = s.control.SetWriteDeadline(time.Now().Add(5 * time.Second))
	_, err := s.control.Write(b)
	return err
}

func sleep(ctx context.Context, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}
