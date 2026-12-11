// Package clock reads the host clock that the device service and its
// clients share.
package clock

import (
	"time"

	"golang.org/x/sys/unix"
)

// Clock gives host CLOCK_MONOTONIC times in nanoseconds. Python
// time.monotonic_ns() reads the same clock, so a client compares these
// times with its own times directly.
type Clock interface {
	Now() int64
	Wall() time.Time
	AfterFunc(d time.Duration, f func()) Timer
}

type Timer interface {
	Stop() bool
}

type System struct{}

func (System) Now() int64 {
	var ts unix.Timespec
	if err := unix.ClockGettime(unix.CLOCK_MONOTONIC, &ts); err != nil {
		panic(err)
	}
	return ts.Nano()
}

func (System) Wall() time.Time { return time.Now() }

func (System) AfterFunc(d time.Duration, f func()) Timer { return time.AfterFunc(d, f) }
