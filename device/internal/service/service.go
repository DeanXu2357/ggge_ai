// Package service implements the gRPC contract of the device service.
package service

import (
	"context"
	"fmt"
	"log/slog"
	"sync"
	"time"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

const ContractVersion = "1"

const gestureTimeout = 30 * time.Second

type Config struct {
	Serial       string
	Codec        pb.Codec
	BitRate      uint32
	MaxSize      uint32
	RecordDir    string
	RecordName   string // template; see record.Name
	OffsetWindow time.Duration
}

type Service struct {
	pb.UnimplementedDeviceServiceServer

	cfg       Config
	clock     clock.Clock
	connector link.Connector
	hub       *stream.Hub
	leases    *lease.Manager
	log       *slog.Logger

	mu            sync.Mutex
	link          link.Link
	width, height uint32
}

func New(cfg Config, c clock.Clock, connector link.Connector, idle time.Duration, subscriberBuffer int, log *slog.Logger) *Service {
	return &Service{
		cfg:       cfg,
		clock:     c,
		connector: connector,
		hub:       stream.NewHub(cfg.OffsetWindow, subscriberBuffer),
		leases:    lease.NewManager(c, idle),
		log:       log,
	}
}

func (s *Service) setLink(l link.Link) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.link = l
}

func (s *Service) currentLink() link.Link {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.link
}

func (s *Service) setSize(w, h uint32) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.width, s.height = w, h
}

func (s *Service) GetStatus(context.Context, *pb.GetStatusRequest) (*pb.Status, error) {
	s.mu.Lock()
	w, h := s.width, s.height
	connected := s.link != nil
	s.mu.Unlock()
	st := &pb.Status{
		DeviceSerial:        s.cfg.Serial,
		DeviceConnected:     connected,
		ScreenWidth:         w,
		ScreenHeight:        h,
		Stream:              &pb.StreamConfig{Codec: s.cfg.Codec, BitRate: s.cfg.BitRate, MaxSize: s.cfg.MaxSize},
		IdleTimeoutS:        s.leases.IdleTimeout().Seconds(),
		DefaultRecordingDir: s.cfg.RecordDir,
		ContractVersion:     ContractVersion,
		ClockOffset:         offsetPB(s.hub.Offset()),
	}
	if holder, remain, ok := s.leases.Status(); ok {
		st.Holder = holderPB(holder, remain)
	}
	return st, nil
}

func (s *Service) ForceRelease(_ context.Context, req *pb.ForceReleaseRequest) (*pb.ForceReleaseResponse, error) {
	holder, remain := lease.Holder{}, time.Duration(0)
	if h, r, ok := s.leases.Status(); ok {
		holder, remain = h, r
	}
	ended, _, ok := s.leases.End(lease.Forced)
	if !ok {
		return &pb.ForceReleaseResponse{}, nil
	}
	if ended.ID != holder.ID {
		holder, remain = ended, 0
	}
	s.log.Info("lease forced", "holder", ended.Name, "pid", ended.PID, "reason", req.GetReason())
	return &pb.ForceReleaseResponse{Released: true, Previous: holderPB(holder, remain)}, nil
}

func holderPB(h lease.Holder, remain time.Duration) *pb.LeaseHolder {
	return &pb.LeaseHolder{ClientName: h.Name, ClientPid: h.PID, SinceHostNs: h.SinceNs, IdleRemainingS: remain.Seconds()}
}

func offsetPB(o stream.Offset) *pb.ClockOffset {
	return &pb.ClockOffset{OffsetNs: o.OffsetNs, WindowNs: o.WindowNs, UpdatedHostNs: o.UpdatedNs}
}

func codecPB(name string) pb.Codec {
	switch name {
	case "h264":
		return pb.Codec_CODEC_H264
	case "h265":
		return pb.Codec_CODEC_H265
	}
	return pb.Codec_CODEC_UNSPECIFIED
}

func framePB(f *stream.Frame) *pb.Frame {
	return &pb.Frame{
		N:               f.N,
		Codec:           codecPB(f.Codec),
		Width:           f.Packet.Width,
		Height:          f.Packet.Height,
		DeviceCaptureNs: f.DeviceCaptureNs,
		HostCaptureNs:   f.HostCaptureNs,
		HostReceiveNs:   f.Packet.ReceiveNs,
		Keyframe:        f.Packet.Key,
		Config:          f.Packet.Config,
		Replay:          f.Replay,
		Payload:         f.Packet.Payload,
	}
}

func heldError(h lease.Holder, remain time.Duration) error {
	return status.Errorf(codes.FailedPrecondition, "the lease is held by %q (pid %d), idle remaining %.1fs",
		h.Name, h.PID, remain.Seconds())
}

func gesture(g *pb.Gesture) (link.Gesture, error) {
	switch k := g.GetKind().(type) {
	case *pb.Gesture_Tap:
		p := k.Tap.GetPoint()
		return link.Tap{X: p.GetX(), Y: p.GetY()}, nil
	case *pb.Gesture_Swipe:
		a, b := k.Swipe.GetStart(), k.Swipe.GetEnd()
		d := time.Duration(k.Swipe.GetDurationS() * float64(time.Second))
		if d < 0 {
			return nil, fmt.Errorf("negative swipe duration")
		}
		return link.Swipe{X1: a.GetX(), Y1: a.GetY(), X2: b.GetX(), Y2: b.GetY(), Duration: d}, nil
	case *pb.Gesture_Key:
		code, err := link.KeyCode(k.Key.GetCode())
		if err != nil {
			return nil, err
		}
		return link.Key{Code: code}, nil
	}
	return nil, fmt.Errorf("empty gesture")
}
