package grpcserver

import (
	"errors"
	"time"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
	"github.com/DeanXu2357/ggge_ai/device/internal/stream"
)

func statusPB(st core.Status) *pb.Status {
	out := &pb.Status{
		DeviceSerial:        st.Serial,
		DeviceConnected:     st.Connected,
		ScreenWidth:         st.Width,
		ScreenHeight:        st.Height,
		Stream:              &pb.StreamConfig{Codec: codecPB(st.Codec), BitRate: st.BitRate, MaxSize: st.MaxSize},
		IdleTimeoutS:        st.IdleTimeout.Seconds(),
		DefaultRecordingDir: st.RecordDir,
		ContractVersion:     ContractVersion,
		ClockOffset:         offsetPB(st.Offset),
	}
	if st.Holder != nil {
		out.Holder = holderPB(*st.Holder)
	}
	return out
}

func holderPB(h core.HolderStatus) *pb.LeaseHolder {
	return &pb.LeaseHolder{ClientName: h.Name, ClientPid: h.PID, SinceHostNs: h.SinceNs, IdleRemainingS: h.IdleRemaining.Seconds()}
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

func codecName(c pb.Codec) string {
	switch c {
	case pb.Codec_CODEC_H264:
		return "h264"
	case pb.Codec_CODEC_H265:
		return "h265"
	case pb.Codec_CODEC_RAW:
		return "raw"
	}
	return ""
}

func eventPB(ev core.Event) *pb.SubscribeEvent {
	switch {
	case ev.Frame != nil:
		return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_Frame{Frame: framePB(ev.Frame)}}
	case ev.RecordingStarted != nil:
		r := ev.RecordingStarted
		return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_RecordingStarted{RecordingStarted: &pb.RecordingStarted{
			RecordingId:     r.ID,
			VideoPath:       r.VideoPath,
			IndexPath:       r.IndexPath,
			StartWallUnixNs: r.StartWallUnixNs,
			FirstN:          r.FirstN,
			KeyframeN:       r.KeyframeN,
			ClockOffset:     offsetPB(r.Offset),
		}}}
	case ev.RecordingStopped != nil:
		r := ev.RecordingStopped
		return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_RecordingStopped{RecordingStopped: &pb.RecordingStopped{
			RecordingId: r.ID, LastN: r.LastN, Reason: stopReasonPB(r.Reason),
		}}}
	case ev.RecordingRejected != nil:
		r := ev.RecordingRejected
		return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_RecordingRejected{RecordingRejected: &pb.RecordingRejected{Reason: r.Reason, Path: r.Path}}}
	}
	return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_Interrupted{Interrupted: &pb.StreamInterrupted{Reason: ev.Interrupted}}}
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

func stopReasonPB(r core.StopReason) pb.StopReason {
	switch r {
	case core.StopClient:
		return pb.StopReason_STOP_REASON_CLIENT
	case core.StopDisconnect:
		return pb.StopReason_STOP_REASON_DISCONNECT
	case core.StopDeviceLost:
		return pb.StopReason_STOP_REASON_DEVICE_LOST
	case core.StopError:
		return pb.StopReason_STOP_REASON_ERROR
	}
	return pb.StopReason_STOP_REASON_UNSPECIFIED
}

func endedPB(requestID uint64, r lease.EndReason) *pb.ControlEvent {
	return &pb.ControlEvent{RequestId: requestID, Event: &pb.ControlEvent_Ended{Ended: &pb.LeaseEnded{Reason: endReasonPB(r)}}}
}

func endReasonPB(r lease.EndReason) pb.LeaseEndReason {
	switch r {
	case lease.Released:
		return pb.LeaseEndReason_LEASE_END_REASON_RELEASED
	case lease.IdleTimeout:
		return pb.LeaseEndReason_LEASE_END_REASON_IDLE_TIMEOUT
	case lease.Forced:
		return pb.LeaseEndReason_LEASE_END_REASON_FORCED
	case lease.DeviceLost:
		return pb.LeaseEndReason_LEASE_END_REASON_DEVICE_LOST
	}
	return pb.LeaseEndReason_LEASE_END_REASON_UNSPECIFIED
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
			return nil, errors.New("negative swipe duration")
		}
		return link.Swipe{X1: a.GetX(), Y1: a.GetY(), X2: b.GetX(), Y2: b.GetY(), Duration: d}, nil
	case *pb.Gesture_Key:
		code, err := link.KeyCode(k.Key.GetCode())
		if err != nil {
			return nil, err
		}
		return link.Key{Code: code}, nil
	}
	return nil, errors.New("empty gesture")
}

func requestError(err error) *pb.ControlEvent {
	return &pb.ControlEvent{Event: &pb.ControlEvent_Error{Error: &pb.RequestError{Message: err.Error()}}}
}
