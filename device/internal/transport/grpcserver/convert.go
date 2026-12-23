package grpcserver

import (
	"errors"
	"fmt"
	"math"
	"runtime/debug"
	"time"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const maxSwipeDurationS = 30

func statusPB(st core.Status) *pb.Status {
	out := &pb.Status{
		DeviceSerial:    st.Serial,
		PhoneState:      phoneStatePB(st.State),
		ScreenWidth:     st.Width,
		ScreenHeight:    st.Height,
		Stream:          streamPB(st),
		ContractVersion: ContractVersion,
		ClockOffset:     offsetPB(st.Offset),
		Build:           serviceBuild,
	}
	if st.Holder != nil {
		out.Holder = holderPB(*st.Holder)
	}
	return out
}

func streamPB(st core.Status) *pb.StreamConfig {
	return &pb.StreamConfig{Codec: codecPB(st.Codec), BitRate: st.BitRate, MaxSize: st.MaxSize}
}

func environmentPB(st core.Status, phone core.Phone, p Parameters) *pb.Environment {
	return &pb.Environment{
		Service: &pb.ServiceVersion{
			ContractVersion:     ContractVersion,
			Build:               serviceBuild,
			ScrcpyServerVersion: p.ScrcpyServerVersion,
		},
		Platform: &pb.PlatformVersion{
			Serial:           st.Serial,
			Kind:             platformKindPB(p.PlatformKind),
			Manufacturer:     phone.Manufacturer,
			Model:            phone.Model,
			Hardware:         phone.Hardware,
			AndroidVersion:   phone.AndroidVersion,
			AndroidSdk:       phone.AndroidSDK,
			BuildFingerprint: phone.BuildFingerprint,
		},
		Game: &pb.GameVersion{
			Package:     phone.Game.Package,
			VersionName: phone.Game.VersionName,
			VersionCode: phone.Game.VersionCode,
			UpdatedAt:   phone.Game.UpdatedAt,
		},
		Parameters: &pb.EnvironmentParameters{
			DisplayWidth:   phone.Display.Width,
			DisplayHeight:  phone.Display.Height,
			DisplayDensity: phone.Display.Density,
			Stream:         streamPB(st),
			GesturePath:    gesturePathPB(p.GesturePath),
			OffsetWindowNs: st.Offset.WindowNs,
		},
	}
}

func platformKindPB(kind string) pb.PlatformKind {
	switch kind {
	case "phone":
		return pb.PlatformKind_PLATFORM_KIND_PHONE
	case "emulator":
		return pb.PlatformKind_PLATFORM_KIND_EMULATOR
	}
	return pb.PlatformKind_PLATFORM_KIND_UNSPECIFIED
}

func gesturePathPB(path string) pb.GesturePath {
	switch path {
	case "scrcpy":
		return pb.GesturePath_GESTURE_PATH_SCRCPY
	case "adb":
		return pb.GesturePath_GESTURE_PATH_ADB
	}
	return pb.GesturePath_GESTURE_PATH_UNSPECIFIED
}

var serviceBuild = buildPB(debug.ReadBuildInfo())

func buildPB(info *debug.BuildInfo, ok bool) *pb.Build {
	b := &pb.Build{}
	if !ok {
		return b
	}
	for _, s := range info.Settings {
		switch s.Key {
		case "vcs.revision":
			b.Revision = s.Value
		case "vcs.time":
			b.Time = s.Value
		case "vcs.modified":
			b.Modified = s.Value == "true"
		}
	}
	return b
}

func phoneStatePB(s core.PhoneState) pb.PhoneState {
	switch s {
	case core.PhoneIdle:
		return pb.PhoneState_PHONE_STATE_IDLE
	case core.PhoneConnecting:
		return pb.PhoneState_PHONE_STATE_CONNECTING
	case core.PhoneConnected:
		return pb.PhoneState_PHONE_STATE_CONNECTED
	case core.PhoneRetrying:
		return pb.PhoneState_PHONE_STATE_RETRYING
	}
	return pb.PhoneState_PHONE_STATE_UNSPECIFIED
}

func holderPB(h core.Holder) *pb.Holder {
	return &pb.Holder{ClientName: h.Name, ClientPid: h.PID, SinceHostNs: h.SinceNs}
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

func eventPB(ev core.Event) *pb.ControlEvent {
	if ev.Frame != nil {
		return &pb.ControlEvent{Event: &pb.ControlEvent_Frame{Frame: framePB(ev.Frame)}}
	}
	return &pb.ControlEvent{Event: &pb.ControlEvent_Interrupted{Interrupted: &pb.StreamInterrupted{Reason: ev.Interrupted}}}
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
		Payload:         f.Packet.Payload,
	}
}

func endedPB(requestID uint64, r core.EndReason) *pb.ControlEvent {
	return &pb.ControlEvent{RequestId: requestID, Event: &pb.ControlEvent_Ended{Ended: &pb.ControlEnded{Reason: endReasonPB(r)}}}
}

func endReasonPB(r core.EndReason) pb.ControlEndReason {
	switch r {
	case core.EndReleased:
		return pb.ControlEndReason_CONTROL_END_REASON_RELEASED
	case core.EndForced:
		return pb.ControlEndReason_CONTROL_END_REASON_FORCED
	case core.EndOverflow:
		return pb.ControlEndReason_CONTROL_END_REASON_OVERFLOW
	case core.EndStopped:
		return pb.ControlEndReason_CONTROL_END_REASON_STOPPED
	}
	return pb.ControlEndReason_CONTROL_END_REASON_UNSPECIFIED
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
