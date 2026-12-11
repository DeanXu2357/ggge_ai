// Package record writes a recording of the stream: the packets in an
// Annex-B file and an index with one row for each packet.
package record

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

const (
	VideoExt = ".h264"
	IndexExt = ".index.jsonl"
)

var (
	ErrExists  = errors.New("the recording file exists")
	ErrNoFrame = errors.New("no keyframe yet")
	ErrName    = errors.New("the file name must not contain a path separator")
)

var unsafeChars = regexp.MustCompile(`[^A-Za-z0-9._-]+`)

// Name fills a name template: {time} becomes the start wall time as
// yyyyMMdd-HHmmss and {client} becomes the client name.
func Name(template string, wall time.Time, client string) string {
	client = unsafeChars.ReplaceAllString(client, "_")
	if client == "" {
		client = "client"
	}
	r := strings.NewReplacer("{time}", wall.Format("20060102-150405"), "{client}", client)
	return r.Replace(template)
}

type Meta struct {
	Type            string        `json:"type"`
	ID              string        `json:"recording_id"`
	StartWallUnixNs int64         `json:"start_wall_unix_ns"`
	Codec           string        `json:"codec"`
	Width           uint32        `json:"width"`
	Height          uint32        `json:"height"`
	FirstN          uint64        `json:"first_n"`
	KeyframeN       uint64        `json:"keyframe_n"`
	Offset          stream.Offset `json:"clock_offset"`
}

type row struct {
	Type            string `json:"type"`
	N               uint64 `json:"n"`
	DeviceCaptureNs int64  `json:"device_capture_ns"`
	HostCaptureNs   int64  `json:"host_capture_ns"`
	HostReceiveNs   int64  `json:"host_receive_ns"`
	Key             bool   `json:"keyframe"`
	Config          bool   `json:"config"`
	ByteOffset      int64  `json:"byte_offset"`
	Size            int    `json:"size"`
}

type offsetRow struct {
	Type string `json:"type"`
	stream.Offset
}

type stopRow struct {
	Type   string `json:"type"`
	LastN  uint64 `json:"last_n"`
	Reason string `json:"reason"`
}

type Recorder struct {
	ID        string
	VideoPath string
	IndexPath string
	Meta      Meta
	video     *os.File
	index     *os.File
	vbuf      *bufio.Writer
	ibuf      *bufio.Writer
	enc       *json.Encoder
	written   int64
	lastN     uint64
}

// Start creates both files and writes the cached packets. It refuses when
// either file exists. cached must start with the config packet. firstN is
// the first packet after the request.
func Start(dir, name string, cached []stream.Frame, firstN uint64, wall time.Time, offset stream.Offset) (*Recorder, error) {
	if strings.ContainsRune(name, os.PathSeparator) {
		return nil, ErrName
	}
	if len(cached) < 2 || !cached[0].Packet.Config || !cached[1].Packet.Key {
		return nil, ErrNoFrame
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	base := filepath.Join(dir, name)
	r := &Recorder{ID: name, VideoPath: base + VideoExt, IndexPath: base + IndexExt, lastN: 0}
	var err error
	if r.video, err = create(r.VideoPath); err != nil {
		return nil, err
	}
	if r.index, err = create(r.IndexPath); err != nil {
		r.video.Close()
		os.Remove(r.VideoPath)
		return nil, err
	}
	r.vbuf = bufio.NewWriterSize(r.video, 1<<20)
	r.ibuf = bufio.NewWriter(r.index)
	r.enc = json.NewEncoder(r.ibuf)
	key := cached[1]
	r.Meta = Meta{
		Type: "meta", ID: name, StartWallUnixNs: wall.UnixNano(), Codec: key.Codec,
		Width: key.Packet.Width, Height: key.Packet.Height,
		FirstN: firstN, KeyframeN: key.N, Offset: offset,
	}
	if err := r.enc.Encode(r.Meta); err != nil {
		r.abort()
		return nil, err
	}
	for _, f := range cached {
		if err := r.Write(f); err != nil {
			r.abort()
			return nil, err
		}
	}
	return r, nil
}

func create(path string) (*os.File, error) {
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if errors.Is(err, os.ErrExist) {
		return nil, fmt.Errorf("%w: %s", ErrExists, path)
	}
	return f, err
}

// Write appends one packet. A packet that the recorder has already written
// is skipped, because the cached packets and the live packets overlap.
func (r *Recorder) Write(f stream.Frame) error {
	if f.N <= r.lastN {
		return nil
	}
	if _, err := r.vbuf.Write(f.Packet.Payload); err != nil {
		return err
	}
	if err := r.enc.Encode(row{
		Type: "frame", N: f.N, DeviceCaptureNs: f.DeviceCaptureNs, HostCaptureNs: f.HostCaptureNs,
		HostReceiveNs: f.Packet.ReceiveNs, Key: f.Packet.Key, Config: f.Packet.Config,
		ByteOffset: r.written, Size: len(f.Packet.Payload),
	}); err != nil {
		return err
	}
	r.written += int64(len(f.Packet.Payload))
	r.lastN = f.N
	return nil
}

func (r *Recorder) WriteOffset(o stream.Offset) error {
	return r.enc.Encode(offsetRow{Type: "offset", Offset: o})
}

func (r *Recorder) LastN() uint64 { return r.lastN }

// Close writes the stop row and closes both files.
func (r *Recorder) Close(reason string) error {
	err := r.enc.Encode(stopRow{Type: "stop", LastN: r.lastN, Reason: reason})
	err = errors.Join(err, r.vbuf.Flush(), r.ibuf.Flush(), r.video.Close(), r.index.Close())
	return err
}

func (r *Recorder) abort() {
	r.video.Close()
	r.index.Close()
	os.Remove(r.VideoPath)
	os.Remove(r.IndexPath)
}
