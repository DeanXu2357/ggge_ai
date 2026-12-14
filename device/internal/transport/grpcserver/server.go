// Package grpcserver serves the device service over gRPC. It maps the
// messages of proto/ggge/device/v1/device.proto to the calls of core.Device
// and keeps no rule of its own.
package grpcserver

import (
	"context"
	"errors"
	"io"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
)

const ContractVersion = "1"

type Server struct {
	pb.UnimplementedDeviceServiceServer
	d *core.Device
}

func New(d *core.Device) *Server { return &Server{d: d} }

func (s *Server) GetStatus(context.Context, *pb.GetStatusRequest) (*pb.Status, error) {
	return statusPB(s.d.Status()), nil
}

func (s *Server) ForceRelease(_ context.Context, req *pb.ForceReleaseRequest) (*pb.ForceReleaseResponse, error) {
	prev, ok := s.d.ForceRelease(req.GetReason())
	if !ok {
		return &pb.ForceReleaseResponse{}, nil
	}
	return &pb.ForceReleaseResponse{Released: true, Previous: holderPB(prev)}, nil
}

func (s *Server) Subscribe(srv pb.DeviceService_SubscribeServer) error {
	first, err := srv.Recv()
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
	sub, err := s.d.Subscribe(open.GetClientName(), accept)
	if errors.Is(err, core.ErrCodecNotAccepted) {
		return status.Errorf(codes.FailedPrecondition, "the service sends %s only", s.d.Status().Codec)
	}
	if err != nil {
		return err
	}
	defer sub.Close()

	bad := make(chan error, 1)
	go func() {
		for {
			req, err := srv.Recv()
			if err != nil {
				// io.EOF: the client sends no more commands, but it still
				// reads frames. Other errors end the stream through its
				// context.
				return
			}
			switch op := req.GetOp().(type) {
			case *pb.SubscribeRequest_StartRecording:
				sub.StartRecording(op.StartRecording.GetDirectory(), op.StartRecording.GetFileName())
			case *pb.SubscribeRequest_StopRecording:
				sub.StopRecording()
			case *pb.SubscribeRequest_Open:
				bad <- status.Error(codes.InvalidArgument, "the subscription is already open")
				return
			default:
				bad <- status.Error(codes.InvalidArgument, "empty request")
				return
			}
		}
	}()

	for {
		select {
		case <-srv.Context().Done():
			return nil
		case err := <-bad:
			return err
		case ev, ok := <-sub.Events():
			if !ok {
				if err := sub.Err(); err != nil {
					return status.Error(codes.ResourceExhausted, err.Error())
				}
				return nil
			}
			if err := srv.Send(eventPB(ev)); err != nil {
				return err
			}
		}
	}
}

// Control holds the control lease for one client. The stream is the lease:
// when the stream closes, the lease ends.
func (s *Server) Control(stream pb.DeviceService_ControlServer) error {
	first, err := stream.Recv()
	if err != nil {
		return err
	}
	open := first.GetOpen()
	if open == nil {
		return status.Error(codes.InvalidArgument, "the first message must be open")
	}
	cs, err := s.d.Acquire(stream.Context(), open.GetClientName(), open.GetClientPid())
	var held *core.HeldError
	switch {
	case errors.Is(err, core.ErrPhoneNotConnected):
		return status.Error(codes.Unavailable, err.Error())
	case errors.As(err, &held):
		return status.Error(codes.FailedPrecondition, held.Error())
	case err != nil:
		return err
	}
	if err := stream.Send(&pb.ControlEvent{
		RequestId: first.GetRequestId(),
		Event:     &pb.ControlEvent_Granted{Granted: &pb.LeaseGranted{IdleTimeoutS: cs.IdleTimeout().Seconds()}},
	}); err != nil {
		return err
	}

	requests := make(chan *pb.ControlRequest)
	recvErr := make(chan error, 1)
	go func() {
		for {
			req, err := stream.Recv()
			if err != nil {
				recvErr <- err
				return
			}
			select {
			case requests <- req:
			case <-stream.Context().Done():
				return
			}
		}
	}()

	for {
		select {
		case <-cs.Done():
			return stream.Send(endedPB(0, cs.Reason()))
		case err := <-recvErr:
			if errors.Is(err, io.EOF) {
				return nil
			}
			return err
		case req := <-requests:
			ev, done := s.control(stream.Context(), cs, req)
			if ev != nil {
				ev.RequestId = req.GetRequestId()
				if err := stream.Send(ev); err != nil {
					return err
				}
			}
			if done {
				return nil
			}
		}
	}
}

// control answers one request. done is true when the stream must end.
func (s *Server) control(ctx context.Context, cs *core.ControlSession, req *pb.ControlRequest) (*pb.ControlEvent, bool) {
	switch op := req.GetOp().(type) {
	case *pb.ControlRequest_Renew:
		remain, err := cs.Renew()
		if err != nil {
			return nil, false // the Done case of the loop reports the end
		}
		return &pb.ControlEvent{Event: &pb.ControlEvent_Renewed{Renewed: &pb.Renewed{IdleRemainingS: remain.Seconds()}}}, false
	case *pb.ControlRequest_Release:
		return endedPB(0, cs.Release()), true
	case *pb.ControlRequest_Gesture:
		g, err := gesture(op.Gesture)
		if err != nil {
			return requestError(err), false
		}
		inj, err := cs.Gesture(ctx, g)
		if errors.Is(err, lease.ErrEnded) {
			return nil, false
		}
		if err != nil {
			return requestError(err), false
		}
		return &pb.ControlEvent{Event: &pb.ControlEvent_GestureDone{GestureDone: &pb.GestureDone{HostSentNs: inj.SentNs, HostDoneNs: inj.DoneNs}}}, false
	case *pb.ControlRequest_Open:
		return requestError(errors.New("the lease is already open")), false
	}
	return requestError(errors.New("empty request")), false
}
