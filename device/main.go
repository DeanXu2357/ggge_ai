// Command ggge-device is the device service. It owns one phone and gives
// it to one client at a time: that client reads the screen stream and sends
// gestures. The service connects to the phone only while a client holds it. Clients talk to it over gRPC on a Unix socket; the
// contract is proto/ggge/device/v1/device.proto.
//
//	ggge-device --serial R5CRC37JBYJ --platform-kind phone --scrcpy-server device/third_party/scrcpy-server
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"google.golang.org/grpc"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/adb"
	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/phonesession"
	"github.com/DeanXu2357/ggge_ai/device/internal/scrcpy"
	"github.com/DeanXu2357/ggge_ai/device/internal/transport/grpcserver"
)

// A client can fall this many packets behind before the service ends its
// control session: about 100 s at 10 frames each second.
const clientBuffer = 1024

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ggge-device:", err)
		os.Exit(1)
	}
}

func defaultSocket() string {
	if dir := os.Getenv("XDG_RUNTIME_DIR"); dir != "" {
		return filepath.Join(dir, "ggge-device.sock")
	}
	return "/tmp/ggge-device.sock"
}

func run() error {
	fs := flag.CommandLine
	serial := fs.String("serial", "", "adb serial of the phone (required)")
	platformKind := fs.String("platform-kind", "", "phone or emulator (required, because an emulator can hide itself from the service)")
	socket := fs.String("socket", defaultSocket(), "Unix socket path")
	codec := fs.String("codec", "h264", "video codec: h264 or h265")
	bitRate := fs.String("bit-rate", "32M", "video bit rate, for example 32M")
	maxSize := fs.Int("max-size", 0, "longest video side in pixels; 0 is the full size")
	gesture := fs.String("gesture", "scrcpy", "gesture path: scrcpy or adb")
	server := fs.String("scrcpy-server", "device/third_party/scrcpy-server", "scrcpy-server "+scrcpy.ServerVersion+" file")
	offsetWindow := fs.Duration("offset-window", 60*time.Second, "window of the clock offset estimate")
	adbPath := fs.String("adb", "adb", "adb binary")
	flag.Parse()
	if *serial == "" {
		return errors.New("--serial is required")
	}
	if *platformKind != "phone" && *platformKind != "emulator" {
		return errors.New("--platform-kind is required: phone or emulator")
	}
	rate, err := parseRate(*bitRate)
	if err != nil {
		return err
	}
	if *codec != "h264" && *codec != "h265" {
		return fmt.Errorf("unknown codec %q", *codec)
	}
	if *gesture != "scrcpy" && *gesture != "adb" {
		return fmt.Errorf("unknown gesture path %q", *gesture)
	}
	if *maxSize < 0 {
		return fmt.Errorf("negative --max-size %d", *maxSize)
	}
	if *offsetWindow <= 0 {
		return fmt.Errorf("non-positive --offset-window %v", *offsetWindow)
	}
	if _, err := os.Stat(*server); err != nil {
		return fmt.Errorf("scrcpy-server: %w (run scripts/fetch_scrcpy_server.sh)", err)
	}

	lis, err := listen(*socket)
	if err != nil {
		return err
	}

	log := slog.New(slog.NewTextHandler(os.Stderr, nil))
	c := clock.System{}
	phoneAdb := adb.Runner{Path: *adbPath, Serial: *serial}
	conn := scrcpy.NewConnector(scrcpy.Config{
		Adb: phoneAdb, Clock: c, ServerPath: *server,
		Codec: *codec, BitRate: rate, MaxSize: *maxSize, AdbInput: *gesture == "adb", Log: log,
	})
	phone := phonesession.New(conn, phonesession.Config{
		Serial: *serial, Codec: *codec, BitRate: uint32(rate), MaxSize: uint32(*maxSize),
		OffsetWindow: *offsetWindow, Buffer: clientBuffer,
	}, c, log)
	defer phone.Close()

	gs := grpc.NewServer()
	pb.RegisterDeviceServiceServer(gs, grpcserver.New(phone, adb.PhoneReader{Runner: phoneAdb},
		grpcserver.Parameters{
			PlatformKind: *platformKind, GesturePath: *gesture, ScrcpyServerVersion: scrcpy.ServerVersion,
		}))

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	log.Info("device service listening", "socket", *socket, "serial", *serial, "gesture", *gesture)
	serveErr := make(chan error, 1)
	go func() { serveErr <- gs.Serve(lis) }()

	var serveResult error
	select {
	case serveResult = <-serveErr:
		phone.Close()
	case <-ctx.Done():
		phone.Close()
		t := time.AfterFunc(5*time.Second, gs.Stop)
		gs.GracefulStop()
		t.Stop()
		<-serveErr
	}
	_ = os.Remove(*socket)
	return serveResult
}

// listen removes a socket file that no process serves, then listens.
func listen(path string) (net.Listener, error) {
	if _, err := os.Stat(path); err == nil {
		if c, err := net.DialTimeout("unix", path, time.Second); err == nil {
			c.Close()
			return nil, fmt.Errorf("a device service already serves %s", path)
		}
		if err := os.Remove(path); err != nil {
			return nil, err
		}
	}
	lis, err := net.Listen("unix", path)
	if err != nil {
		return nil, err
	}
	if err := os.Chmod(path, 0o660); err != nil {
		lis.Close()
		return nil, err
	}
	return lis, nil
}

func parseRate(s string) (int, error) {
	orig := s
	mult := 1
	switch {
	case strings.HasSuffix(s, "M"):
		mult, s = 1_000_000, strings.TrimSuffix(s, "M")
	case strings.HasSuffix(s, "K"):
		mult, s = 1_000, strings.TrimSuffix(s, "K")
	}
	n, err := strconv.Atoi(s)
	if err != nil || n <= 0 {
		return 0, fmt.Errorf("bad bit rate %q", orig)
	}
	return n * mult, nil
}
