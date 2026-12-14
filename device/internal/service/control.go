package service

import (
	"context"
	"errors"
	"io"

	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
)

// Control holds the control lease for one client. The stream is the lease:
// when the stream closes, the lease ends.
func (s *Service) Control(stream pb.DeviceService_ControlServer) error {
	first, err := stream.Recv()
	if err != nil {
		return err
	}
	open := first.GetOpen()
	if open == nil {
		return status.Error(codes.InvalidArgument, "the first message must be open")
	}
	if s.currentLink() == nil {
		return status.Error(codes.Unavailable, "the phone is not connected")
	}
	l, err := s.leases.Acquire(open.GetClientName(), open.GetClientPid())
	var held *lease.HeldError
	if errors.As(err, &held) {
		return heldError(held.Holder, held.IdleRemaining)
	}
	holder := l.Holder()
	s.log.Info("lease granted", "holder", holder.Name, "pid", holder.PID)
	defer s.leases.Release(l, lease.Disconnected)
	if err := stream.Send(&pb.ControlEvent{
		RequestId: first.GetRequestId(),
		Event:     &pb.ControlEvent_Granted{Granted: &pb.LeaseGranted{IdleTimeoutS: s.leases.IdleTimeout().Seconds()}},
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
		case reason := <-l.Ended():
			return s.sendEnded(stream, l, reason)
		case err := <-recvErr:
			if errors.Is(err, io.EOF) {
				return nil
			}
			return err
		case req := <-requests:
			ev, done := s.handleControl(stream.Context(), l, req)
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

func (s *Service) sendEnded(stream pb.DeviceService_ControlServer, l *lease.Lease, reason lease.EndReason) error {
	h := l.Holder()
	s.log.Info("lease ended", "holder", h.Name, "pid", h.PID, "reason", reason)
	return stream.Send(&pb.ControlEvent{Event: &pb.ControlEvent_Ended{Ended: &pb.LeaseEnded{Reason: endReasonPB(reason)}}})
}

// handleControl answers one request. done is true when the stream must end.
func (s *Service) handleControl(ctx context.Context, l *lease.Lease, req *pb.ControlRequest) (*pb.ControlEvent, bool) {
	switch op := req.GetOp().(type) {
	case *pb.ControlRequest_Renew:
		if err := s.leases.Touch(l); err != nil {
			return nil, false // the Ended case of the loop reports the end
		}
		_, remain, _ := s.leases.Status()
		return &pb.ControlEvent{Event: &pb.ControlEvent_Renewed{Renewed: &pb.Renewed{IdleRemainingS: remain.Seconds()}}}, false
	case *pb.ControlRequest_Release:
		s.leases.Release(l, lease.Released)
		<-l.Ended()
		h := l.Holder()
		s.log.Info("lease released", "holder", h.Name, "pid", h.PID)
		return &pb.ControlEvent{Event: &pb.ControlEvent_Ended{Ended: &pb.LeaseEnded{Reason: pb.LeaseEndReason_LEASE_END_REASON_RELEASED}}}, true
	case *pb.ControlRequest_Gesture:
		g, err := gesture(op.Gesture)
		if err != nil {
			return requestError(err), false
		}
		if err := s.leases.Touch(l); err != nil {
			return nil, false
		}
		lk := s.currentLink()
		if lk == nil {
			return requestError(errors.New("the phone is not connected")), false
		}
		gctx, cancel := context.WithTimeout(ctx, gestureTimeout)
		defer cancel()
		inj, err := lk.Inject(gctx, g)
		// The idle time starts after the gesture, also after a long swipe.
		_ = s.leases.Touch(l)
		if err != nil {
			return requestError(err), false
		}
		return &pb.ControlEvent{Event: &pb.ControlEvent_GestureDone{GestureDone: &pb.GestureDone{HostSentNs: inj.SentNs, HostDoneNs: inj.DoneNs}}}, false
	case *pb.ControlRequest_Open:
		return requestError(errors.New("the lease is already open")), false
	}
	return requestError(errors.New("empty request")), false
}

func requestError(err error) *pb.ControlEvent {
	return &pb.ControlEvent{Event: &pb.ControlEvent_Error{Error: &pb.RequestError{Message: err.Error()}}}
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
