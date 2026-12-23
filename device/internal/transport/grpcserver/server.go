// Package grpcserver serves the device service over gRPC. It maps the
// messages of proto/ggge/device/v1/device.proto to the calls of
// core.PhoneSession and core.ControlSession and keeps no rule of its own.
package grpcserver

import (
	"context"
	"errors"
	"io"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
)

const ContractVersion = "2"

type Server struct {
	pb.UnimplementedDeviceServiceServer
	phone      core.PhoneSession
	reader     core.PhoneReader
	parameters Parameters
}

// Parameters are the settings of the service that PhoneSession does not know.
type Parameters struct {
	PlatformKind        string // "phone" or "emulator"
	GesturePath         string // "scrcpy" or "adb"
	ScrcpyServerVersion string
}

func New(phone core.PhoneSession, reader core.PhoneReader, parameters Parameters) *Server {
	return &Server{phone: phone, reader: reader, parameters: parameters}
}

func (s *Server) GetStatus(context.Context, *pb.GetStatusRequest) (*pb.Status, error) {
	return statusPB(s.phone.Status()), nil
}

func (s *Server) GetEnvironment(ctx context.Context, req *pb.GetEnvironmentRequest) (*pb.Environment, error) {
	phone, err := s.reader.ReadPhone(ctx, req.GetGamePackage())
	switch {
	case errors.Is(err, core.ErrBadPackage):
		return nil, status.Error(codes.InvalidArgument, err.Error())
	case errors.Is(err, core.ErrNoGame):
		return nil, status.Error(codes.NotFound, err.Error())
	case err != nil:
		return nil, status.Error(codes.Unavailable, err.Error())
	case phone.Emulator && s.parameters.PlatformKind != "emulator":
		return nil, status.Errorf(codes.FailedPrecondition,
			"the service started with --platform-kind %s, but the phone says that it is an emulator", s.parameters.PlatformKind)
	}
	return environmentPB(s.phone.Status(), phone, s.parameters), nil
}

func (s *Server) ForceRelease(_ context.Context, req *pb.ForceReleaseRequest) (*pb.ForceReleaseResponse, error) {
	prev, ok := s.phone.ForceRelease(req.GetReason())
	if !ok {
		return &pb.ForceReleaseResponse{}, nil
	}
	return &pb.ForceReleaseResponse{Released: true, Previous: holderPB(prev)}, nil
}

// inbound is one item from the receive goroutine of Control: a reply to a
// gesture, or a request that the send loop answers.
type inbound struct {
	reply *pb.ControlEvent
	req   *pb.ControlRequest
}

// Control holds the control session of one client. The stream is the
// control session: when the stream closes, the control session ends.
func (s *Server) Control(stream pb.DeviceService_ControlServer) error {
	first, err := stream.Recv()
	if err != nil {
		return err
	}

	open := first.GetOpen()
	if open == nil {
		return status.Error(codes.InvalidArgument, "the first message must be open")
	}
	accept := make([]string, 0, len(open.GetAccept()))
	for _, c := range open.GetAccept() {
		accept = append(accept, codecName(c))
	}

	cs, err := s.phone.Open(open.GetClientName(), open.GetClientPid(), accept)
	var held *core.HeldError
	switch {
	case errors.Is(err, core.ErrCodecNotAccepted):
		return status.Errorf(codes.FailedPrecondition, "the service sends %s only", s.phone.Status().Codec)
	case errors.As(err, &held):
		return status.Error(codes.FailedPrecondition, held.Error())
	case errors.Is(err, core.ErrStopped):
		return status.Error(codes.Unavailable, err.Error())
	case err != nil:
		return err
	}
	defer cs.Close()

	if err := stream.Send(&pb.ControlEvent{
		RequestId: first.GetRequestId(),
		Event:     &pb.ControlEvent_Granted{Granted: &pb.ControlGranted{}},
	}); err != nil {
		return err
	}

	// The receive goroutine runs each gesture itself, so that a gesture
	// that waits for the phone does not stop the frames. One channel keeps
	// the order of the gesture replies and the later requests.
	in := make(chan inbound)
	recvErr := make(chan error, 1)
	go func() {
		for {
			req, err := stream.Recv()
			if err != nil {
				recvErr <- err
				return
			}
			item := inbound{req: req}
			if g := req.GetGesture(); g != nil {
				item = inbound{reply: s.gesture(stream.Context(), cs, g)}
				if item.reply == nil {
					continue
				}
				item.reply.RequestId = req.GetRequestId()
			}
			select {
			case in <- item:
			case <-stream.Context().Done():
				return
			}
		}
	}()

	for {
		select {
		case <-cs.Done():
			return stream.Send(endedPB(0, cs.Reason()))
		default:
		}
		select {
		case <-cs.Done():
			return stream.Send(endedPB(0, cs.Reason()))
		case ev, ok := <-cs.Events():
			if !ok {
				return stream.Send(endedPB(0, cs.Reason()))
			}
			if err := stream.Send(eventPB(ev)); err != nil {
				return err
			}
		case err := <-recvErr:
			if errors.Is(err, io.EOF) {
				return nil
			}
			return err
		case item := <-in:
			if item.reply != nil {
				if err := stream.Send(item.reply); err != nil {
					return err
				}
				continue
			}
			ev, done := answer(cs, item.req)
			ev.RequestId = item.req.GetRequestId()
			if err := stream.Send(ev); err != nil {
				return err
			}
			if done {
				return nil
			}
		}
	}
}

// gesture runs one gesture. It gives no reply when the control session has
// ended, because the send loop then sends ControlEnded.
func (s *Server) gesture(ctx context.Context, cs core.ControlSession, pg *pb.Gesture) *pb.ControlEvent {
	g, err := gesture(pg)
	if err != nil {
		return requestError(err)
	}
	inj, err := cs.Gesture(ctx, g)
	if errors.Is(err, core.ErrControlEnded) {
		return nil
	}
	if err != nil {
		return requestError(err)
	}
	return &pb.ControlEvent{Event: &pb.ControlEvent_GestureDone{GestureDone: &pb.GestureDone{HostSentNs: inj.SentNs, HostDoneNs: inj.DoneNs}}}
}

// answer answers one request that is not a gesture. done is true when the
// stream must end.
func answer(cs core.ControlSession, req *pb.ControlRequest) (*pb.ControlEvent, bool) {
	switch req.GetOp().(type) {
	case *pb.ControlRequest_Release:
		return endedPB(0, cs.Release()), true
	case *pb.ControlRequest_Open:
		return requestError(errors.New("the control session is already open")), false
	}
	return requestError(errors.New("empty request")), false
}
