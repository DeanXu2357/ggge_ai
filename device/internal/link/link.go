// Package link defines the connection between the device service and one
// phone session: the packets that come from the phone and the gestures that
// go to it.
package link

import (
	"context"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"time"
)

// Packet is one packet of the video stream, as the phone sent it.
type Packet struct {
	Config bool // codec config (SPS/PPS); carries no picture and no PTS
	Key    bool
	// PTSMicros is the phone CLOCK_MONOTONIC capture time in microseconds.
	PTSMicros int64
	Width     uint32
	Height    uint32
	// ReceiveNs is the host time when the service read the packet.
	ReceiveNs int64
	Payload   []byte
}

type Gesture interface{ isGesture() }

type Tap struct{ X, Y int32 }

type Swipe struct {
	X1, Y1, X2, Y2 int32
	Duration       time.Duration
}

type Key struct{ Code int32 }

func (Tap) isGesture()   {}
func (Swipe) isGesture() {}
func (Key) isGesture()   {}

// Injected holds the host times around the injection of a gesture. The
// phone reports no time of its own.
type Injected struct {
	SentNs int64
	DoneNs int64
}

// Link is one connected session with the phone.
type Link interface {
	Codec() string
	// Size is the current video size. It is 0 before the phone sends it, and
	// it can change during the session.
	Size() (width, height uint32)
	// Packets is closed when the session ends. Err then gives the cause.
	Packets() <-chan Packet
	Err() error
	Inject(ctx context.Context, g Gesture) (Injected, error)
	Close() error
}

type Connector interface {
	Connect(ctx context.Context) (Link, error)
}

var ErrUnknownKey = errors.New("unknown key code")

var keyCodes = map[string]int32{
	"KEYCODE_HOME":        3,
	"KEYCODE_BACK":        4,
	"KEYCODE_DPAD_UP":     19,
	"KEYCODE_DPAD_DOWN":   20,
	"KEYCODE_DPAD_LEFT":   21,
	"KEYCODE_DPAD_RIGHT":  22,
	"KEYCODE_DPAD_CENTER": 23,
	"KEYCODE_VOLUME_UP":   24,
	"KEYCODE_VOLUME_DOWN": 25,
	"KEYCODE_POWER":       26,
	"KEYCODE_TAB":         61,
	"KEYCODE_SPACE":       62,
	"KEYCODE_ENTER":       66,
	"KEYCODE_DEL":         67,
	"KEYCODE_MENU":        82,
	"KEYCODE_ESCAPE":      111,
	"KEYCODE_APP_SWITCH":  187,
	"KEYCODE_WAKEUP":      224,
}

// KeyCode reads an Android key code name, with or without the KEYCODE_
// prefix, or a decimal key code.
func KeyCode(name string) (int32, error) {
	if n, err := strconv.ParseInt(name, 10, 32); err == nil {
		return int32(n), nil
	}
	upper := strings.ToUpper(name)
	if !strings.HasPrefix(upper, "KEYCODE_") {
		upper = "KEYCODE_" + upper
	}
	if code, ok := keyCodes[upper]; ok {
		return code, nil
	}
	return 0, fmt.Errorf("%w: %q", ErrUnknownKey, name)
}
