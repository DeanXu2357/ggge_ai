package grpcserver

import (
	"errors"
	"fmt"
	"math"
	"time"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const maxSwipeDurationS = 30

func statusPB(st core.Status) *pb.Status {
	out := &pb.Status{
		DeviceSerial:    st.Serial,
		DeviceConnected: st.Connected,
		ScreenWidth:     st.Width,
		ScreenHeight:    st.Height,
		Stream:          &pb.StreamConfig{Codec: codecPB(st.Codec), BitRate: st.BitRate, MaxSize: st.MaxSize},
		ContractVersion: ContractVersion,
		ClockOffset:     offsetPB(st.Offset),
	}
	if st.Holder != nil {
		out.Holder = holderPB(*st.Holder)
	}
	return out
}

func holderPB(h core.Holder) *pb.LeaseHolder {
	return &pb.LeaseHolder{ClientName: h.Name, ClientPid: h.PID, SinceHostNs: h.SinceNs}
}

func offsetPB(o core.Offset) *pb.ClockOffset {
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
	if ev.Frame != nil {
		return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_Frame{Frame: framePB(ev.Frame)}}
	}
	return &pb.SubscribeEvent{Event: &pb.SubscribeEvent_Interrupted{Interrupted: &pb.StreamInterrupted{Reason: ev.Interrupted}}}
}

func framePB(f *core.Frame) *pb.Frame {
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

func endedPB(requestID uint64, r core.EndReason) *pb.ControlEvent {
	return &pb.ControlEvent{RequestId: requestID, Event: &pb.ControlEvent_Ended{Ended: &pb.LeaseEnded{Reason: endReasonPB(r)}}}
}

func endReasonPB(r core.EndReason) pb.LeaseEndReason {
	switch r {
	case core.EndReleased:
		return pb.LeaseEndReason_LEASE_END_REASON_RELEASED
	case core.EndForced:
		return pb.LeaseEndReason_LEASE_END_REASON_FORCED
	case core.EndDeviceLost:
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
		sec := k.Swipe.GetDurationS()
		if math.IsNaN(sec) || math.IsInf(sec, 0) || sec < 0 || sec > maxSwipeDurationS {
			return nil, fmt.Errorf("invalid swipe duration %v", sec)
		}
		d := time.Duration(sec * float64(time.Second))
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
