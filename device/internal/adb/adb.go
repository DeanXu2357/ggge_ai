// Package adb runs adb commands for one phone.
package adb

import (
	"bytes"
	"context"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"time"
)

type Runner struct {
	Path   string // adb binary; "adb" when empty
	Serial string
}

func (r Runner) command(ctx context.Context, args ...string) *exec.Cmd {
	path := r.Path
	if path == "" {
		path = "adb"
	}
	full := append([]string{"-s", r.Serial}, args...)
	cmd := exec.CommandContext(ctx, path, full...)
	// The project requires ADB_LIBUSB=1 for each adb call. Without it, the
	// adb server can start a second device poll thread that drops the phone.
	cmd.Env = append(os.Environ(), "ADB_LIBUSB=1")
	return cmd
}

// Run runs one adb command and returns its standard output. An adb call
// can hang, so each call has a timeout.
func (r Runner) Run(ctx context.Context, timeout time.Duration, args ...string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	cmd := r.command(ctx, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr
	if err := cmd.Run(); err != nil {
		return nil, fmt.Errorf("adb %s: %w: %s", strings.Join(args, " "), err, strings.TrimSpace(stderr.String()))
	}
	return stdout.Bytes(), nil
}

// Start starts a long-running adb command. The caller waits for it.
func (r Runner) Start(args ...string) (*exec.Cmd, error) {
	cmd := r.command(context.Background(), args...)
	return cmd, nil
}
