// Package scrcpy runs scrcpy-server on the phone and speaks its protocol.
//
// The protocol is internal to scrcpy and changes between versions. This
// package follows scrcpy-server 5.0.1 (server/.../device/Streamer.java and
// control/ControlMessageReader.java of tag v5.0.1). Use only that version.
package scrcpy

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
)

const ServerVersion = "5.0.1"

const (
	codecH264 = 0x68323634
	codecH265 = 0x68323635

	flagSession = uint64(1) << 63
	flagConfig  = uint64(1) << 62
	flagKey     = uint64(1) << 61
	ptsMask     = flagKey - 1
)

func codecName(id uint32) (string, error) {
	switch id {
	case codecH264:
		return "h264", nil
	case codecH265:
		return "h265", nil
	case 0:
		return "", errors.New("the phone disabled the video stream")
	case 1:
		return "", errors.New("scrcpy-server reported a configuration error")
	}
	return "", fmt.Errorf("unsupported codec id %#x", id)
}

// header is one 12-byte header of the video socket: a session header or the
// frame header of a media packet.
type header struct {
	session       bool
	width, height uint32
	config, key   bool
	pts           int64
	size          uint32
}

func readHeader(r io.Reader) (header, error) {
	var b [12]byte
	if _, err := io.ReadFull(r, b[:]); err != nil {
		return header{}, err
	}
	first := binary.BigEndian.Uint64(b[:8])
	if first&flagSession != 0 {
		return header{
			session: true,
			width:   binary.BigEndian.Uint32(b[4:8]),
			height:  binary.BigEndian.Uint32(b[8:12]),
		}, nil
	}
	h := header{size: binary.BigEndian.Uint32(b[8:12])}
	if first&flagConfig != 0 {
		h.config = true
		return h, nil
	}
	h.key = first&flagKey != 0
	h.pts = int64(first & ptsMask)
	return h, nil
}

// Android MotionEvent and KeyEvent actions.
const (
	actionDown = 0
	actionUp   = 1
	actionMove = 2
)

const (
	msgInjectKeycode = 0
	msgInjectTouch   = 2
	// scrcpy uses this pointer ID for a finger that is not a mouse.
	pointerGenericFinger = -2
)

// touchMessage encodes TYPE_INJECT_TOUCH_EVENT. The phone ignores the event
// when width and height differ from the current video size.
func touchMessage(action byte, x, y int32, width, height uint16) []byte {
	b := make([]byte, 32)
	b[0] = msgInjectTouch
	b[1] = action
	fingerID := int64(pointerGenericFinger)
	binary.BigEndian.PutUint64(b[2:10], uint64(fingerID))
	binary.BigEndian.PutUint32(b[10:14], uint32(x))
	binary.BigEndian.PutUint32(b[14:18], uint32(y))
	binary.BigEndian.PutUint16(b[18:20], width)
	binary.BigEndian.PutUint16(b[20:22], height)
	var pressure uint16
	if action != actionUp {
		pressure = 0xffff
	}
	binary.BigEndian.PutUint16(b[22:24], pressure)
	// action button and buttons stay 0 for a finger.
	return b
}

// keyMessage encodes TYPE_INJECT_KEYCODE with repeat 0 and no meta state.
func keyMessage(action byte, code int32) []byte {
	b := make([]byte, 14)
	b[0] = msgInjectKeycode
	b[1] = action
	binary.BigEndian.PutUint32(b[2:6], uint32(code))
	return b
}
