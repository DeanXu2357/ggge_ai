package scrcpy

import (
	"bytes"
	"encoding/binary"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestReadHeaderSession(t *testing.T) {
	var b [12]byte
	b[0] = 0x80
	binary.BigEndian.PutUint32(b[4:], 2340)
	binary.BigEndian.PutUint32(b[8:], 1080)
	h, err := readHeader(bytes.NewReader(b[:]))
	require.NoError(t, err)
	require.Equal(t, header{session: true, width: 2340, height: 1080}, h)
}

func TestReadHeaderMediaPacket(t *testing.T) {
	var b [12]byte
	binary.BigEndian.PutUint64(b[:8], flagKey|123456789)
	binary.BigEndian.PutUint32(b[8:], 4096)
	h, err := readHeader(bytes.NewReader(b[:]))
	require.NoError(t, err)
	require.Equal(t, header{key: true, pts: 123456789, size: 4096}, h)
}

func TestReadHeaderConfigPacket(t *testing.T) {
	var b [12]byte
	binary.BigEndian.PutUint64(b[:8], flagConfig)
	binary.BigEndian.PutUint32(b[8:], 30)
	h, err := readHeader(bytes.NewReader(b[:]))
	require.NoError(t, err)
	require.Equal(t, header{config: true, size: 30}, h)
}

func TestTouchMessageLayout(t *testing.T) {
	b := touchMessage(actionDown, 100, 200, 2340, 1080)
	require.Len(t, b, 32)
	require.Equal(t, byte(msgInjectTouch), b[0])
	require.Equal(t, byte(actionDown), b[1])
	require.Equal(t, int64(pointerGenericFinger), int64(binary.BigEndian.Uint64(b[2:10])))
	require.Equal(t, uint32(100), binary.BigEndian.Uint32(b[10:14]))
	require.Equal(t, uint32(200), binary.BigEndian.Uint32(b[14:18]))
	require.Equal(t, uint16(2340), binary.BigEndian.Uint16(b[18:20]))
	require.Equal(t, uint16(1080), binary.BigEndian.Uint16(b[20:22]))
	require.Equal(t, uint16(0xffff), binary.BigEndian.Uint16(b[22:24]))
	require.Equal(t, uint16(0), binary.BigEndian.Uint16(touchMessage(actionUp, 1, 1, 1, 1)[22:24]))
}

func TestKeyMessageLayout(t *testing.T) {
	b := keyMessage(actionUp, 4)
	require.Equal(t, []byte{msgInjectKeycode, actionUp, 0, 0, 0, 4, 0, 0, 0, 0, 0, 0, 0, 0}, b)
}
