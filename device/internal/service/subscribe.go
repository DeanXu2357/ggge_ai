package service

import (
	"errors"
	"path/filepath"
	"slices"
	"time"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/record"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

// Subscribe sends each packet to one client. The client can record the
// stream from now on; the recording ends with the stream.
func (s *Service) Subscribe(srv pb.DeviceService_SubscribeServer) error {
	first, err := srv.Recv()
	if err != nil {
		return err
	}
	open := first.GetOpen()
	if open == nil {
		return status.Error(codes.InvalidArgument, "the first message must be open")
	}
	if accept := open.GetAccept(); len(accept) > 0 && !slices.Contains(accept, s.cfg.Codec) {
		return status.Errorf(codes.FailedPrecondition, "the service sends %s only", s.cfg.Codec)
	}
	sub, replay := s.hub.Subscribe()
	defer sub.Close()
	client := open.GetClientName()
	s.log.Info("subscriber joined", "client", client)

	commands := make(chan *pb.SubscribeRequest)
	go func() {
		for {
			req, err := srv.Recv()
			if err != nil {
				// io.EOF: the client sends no more commands, but it still
				// reads frames. Other errors end the stream through its
				// context.
				return
			}
			select {
			case commands <- req:
			case <-srv.Context().Done():
				return
			}
		}
	}()

	sess := &subscription{s: s, srv: srv, client: client}
	defer sess.stopRecording(pb.StopReason_STOP_REASON_DISCONNECT)
	for i := range replay {
		if err := sess.frame(&replay[i]); err != nil {
			return err
		}
	}
	for {
		select {
		case <-srv.Context().Done():
			return nil
		case <-sub.Done():
			sess.stopRecording(pb.StopReason_STOP_REASON_ERROR)
			return status.Error(codes.ResourceExhausted, sub.Err().Error())
		case cmd := <-commands:
			if err := sess.command(cmd); err != nil {
				return err
			}
		case it := <-sub.Items():
			if err := sess.item(it); err != nil {
				return err
			}
		}
	}
}

type subscription struct {
	s      *Service
	srv    pb.DeviceService_SubscribeServer
	client string
	rec    *record.Recorder
	// pending is a recording request that waits for the first keyframe.
	pending *pendingRecording
}

type pendingRecording struct {
	dir, name string
	wall      time.Time
}

func (x *subscription) item(it stream.Item) error {
	switch {
	case it.Frame != nil:
		return x.frame(it.Frame)
	case it.Offset != nil:
		if x.rec != nil {
			if err := x.rec.WriteOffset(*it.Offset); err != nil {
				return x.recordFailed(err)
			}
		}
		return nil
	default:
		x.stopRecording(pb.StopReason_STOP_REASON_DEVICE_LOST)
		return x.srv.Send(&pb.SubscribeEvent{Event: &pb.SubscribeEvent_Interrupted{Interrupted: &pb.StreamInterrupted{Reason: it.Interrupted}}})
	}
}

func (x *subscription) frame(f *stream.Frame) error {
	if x.pending != nil && !f.Replay && f.Packet.Key {
		p := x.pending
		x.pending = nil
		if err := x.begin(p, f.N); err != nil {
			return err
		}
	}
	if x.rec != nil && !f.Replay {
		if err := x.rec.Write(*f); err != nil {
			if err := x.recordFailed(err); err != nil {
				return err
			}
		}
	}
	return x.srv.Send(&pb.SubscribeEvent{Event: &pb.SubscribeEvent_Frame{Frame: framePB(f)}})
}

func (x *subscription) recordFailed(err error) error {
	x.s.log.Error("recording failed", "client", x.client, "err", err)
	x.stopRecording(pb.StopReason_STOP_REASON_ERROR)
	return nil
}

func (x *subscription) command(cmd *pb.SubscribeRequest) error {
	switch op := cmd.GetOp().(type) {
	case *pb.SubscribeRequest_StartRecording:
		return x.startRecording(op.StartRecording)
	case *pb.SubscribeRequest_StopRecording:
		if x.pending != nil {
			x.pending = nil
			return x.rejected(errors.New("the recording stopped before the first keyframe"), "")
		}
		if x.rec == nil {
			return x.rejected(errors.New("no recording is running"), "")
		}
		x.stopRecording(pb.StopReason_STOP_REASON_CLIENT)
		return nil
	case *pb.SubscribeRequest_Open:
		return status.Error(codes.InvalidArgument, "the subscription is already open")
	}
	return status.Error(codes.InvalidArgument, "empty request")
}

func (x *subscription) startRecording(req *pb.StartRecording) error {
	if x.rec != nil || x.pending != nil {
		return x.rejected(errors.New("a recording is already running on this subscription"), "")
	}
	p := &pendingRecording{dir: req.GetDirectory(), name: req.GetFileName(), wall: x.s.clock.Wall()}
	if p.dir == "" {
		p.dir = x.s.cfg.RecordDir
	}
	if p.name == "" {
		p.name = record.Name(x.s.cfg.RecordName, p.wall, x.client)
	}
	cached, lastN := x.s.hub.Cached()
	if len(cached) == 0 {
		// The stream has no keyframe yet, for example just after the phone
		// session started. The recording starts at the first keyframe.
		x.pending = p
		return nil
	}
	return x.begin(p, lastN+1)
}

func (x *subscription) begin(p *pendingRecording, firstN uint64) error {
	cached, _ := x.s.hub.Cached()
	rec, err := record.Start(p.dir, p.name, cached, firstN, p.wall, x.s.hub.Offset())
	if err != nil {
		return x.rejected(err, filepath.Join(p.dir, p.name))
	}
	x.rec = rec
	x.s.log.Info("recording started", "client", x.client, "video", rec.VideoPath)
	return x.srv.Send(&pb.SubscribeEvent{Event: &pb.SubscribeEvent_RecordingStarted{RecordingStarted: &pb.RecordingStarted{
		RecordingId:     rec.ID,
		VideoPath:       rec.VideoPath,
		IndexPath:       rec.IndexPath,
		StartWallUnixNs: rec.Meta.StartWallUnixNs,
		FirstN:          rec.Meta.FirstN,
		KeyframeN:       rec.Meta.KeyframeN,
		ClockOffset:     offsetPB(rec.Meta.Offset),
	}}})
}

func (x *subscription) rejected(err error, path string) error {
	return x.srv.Send(&pb.SubscribeEvent{Event: &pb.SubscribeEvent_RecordingRejected{RecordingRejected: &pb.RecordingRejected{Reason: err.Error(), Path: path}}})
}

func (x *subscription) stopRecording(reason pb.StopReason) {
	if x.rec == nil {
		return
	}
	rec := x.rec
	x.rec = nil
	if err := rec.Close(reason.String()); err != nil {
		x.s.log.Error("close the recording", "err", err)
	}
	x.s.log.Info("recording stopped", "client", x.client, "video", rec.VideoPath, "reason", reason)
	if reason == pb.StopReason_STOP_REASON_DISCONNECT {
		return
	}
	_ = x.srv.Send(&pb.SubscribeEvent{Event: &pb.SubscribeEvent_RecordingStopped{RecordingStopped: &pb.RecordingStopped{
		RecordingId: rec.ID, LastN: rec.LastN(), Reason: reason,
	}}})
}
