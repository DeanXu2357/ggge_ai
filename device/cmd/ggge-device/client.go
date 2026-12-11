package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"os"
	"strconv"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"

	pb "github.com/DeanXu2357/ggge_ai/device/gen/ggge/device/v1"
)

func dial(socket string) (pb.DeviceServiceClient, func(), error) {
	conn, err := grpc.NewClient("unix://"+socket, grpc.WithTransportCredentials(insecure.NewCredentials()))
	if err != nil {
		return nil, nil, err
	}
	return pb.NewDeviceServiceClient(conn), func() { conn.Close() }, nil
}

func statusCmd(args []string) error {
	fs := flag.NewFlagSet("status", flag.ExitOnError)
	socket := fs.String("socket", defaultSocket(), "Unix socket path")
	_ = fs.Parse(args)
	c, closer, err := dial(*socket)
	if err != nil {
		return err
	}
	defer closer()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	st, err := c.GetStatus(ctx, &pb.GetStatusRequest{})
	if err != nil {
		return err
	}
	fmt.Printf("device %s connected=%v screen=%dx%d codec=%s bit_rate=%d max_size=%d\n",
		st.GetDeviceSerial(), st.GetDeviceConnected(), st.GetScreenWidth(), st.GetScreenHeight(),
		st.GetStream().GetCodec(), st.GetStream().GetBitRate(), st.GetStream().GetMaxSize())
	fmt.Printf("idle_timeout=%.0fs record_dir=%s contract=%s clock_offset_ns=%d\n",
		st.GetIdleTimeoutS(), st.GetDefaultRecordingDir(), st.GetContractVersion(), st.GetClockOffset().GetOffsetNs())
	if h := st.GetHolder(); h != nil {
		fmt.Printf("lease: %s (pid %d), idle remaining %.1fs\n", h.GetClientName(), h.GetClientPid(), h.GetIdleRemainingS())
	} else {
		fmt.Println("lease: free")
	}
	return nil
}

func watch(args []string) error {
	fs := flag.NewFlagSet("watch", flag.ExitOnError)
	socket := fs.String("socket", defaultSocket(), "Unix socket path")
	seconds := fs.Float64("seconds", 10, "how long to watch; 0 is until interrupted")
	rec := fs.Bool("record", false, "record the stream while watching")
	dir := fs.String("dir", "", "recording directory; empty is the service default")
	name := fs.String("name", "", "recording file name without extension; empty is the service default")
	_ = fs.Parse(args)
	c, closer, err := dial(*socket)
	if err != nil {
		return err
	}
	defer closer()
	ctx := context.Background()
	if *seconds > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, time.Duration(*seconds*float64(time.Second)))
		defer cancel()
	}
	st, err := c.Subscribe(ctx)
	if err != nil {
		return err
	}
	if err := st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_Open{Open: &pb.Subscribe{ClientName: "ggge-device watch"}}}); err != nil {
		return err
	}
	if *rec {
		if err := st.Send(&pb.SubscribeRequest{Op: &pb.SubscribeRequest_StartRecording{StartRecording: &pb.StartRecording{Directory: *dir, FileName: *name}}}); err != nil {
			return err
		}
	}
	var frames, replay, keys int
	var bytes int64
	var lastN uint64
	tick := time.Now()
	for {
		ev, err := st.Recv()
		if err != nil {
			if ctx.Err() != nil {
				fmt.Printf("total: frames=%d replay=%d keyframes=%d bytes=%d last_n=%d\n", frames, replay, keys, bytes, lastN)
				return nil
			}
			return err
		}
		switch e := ev.GetEvent().(type) {
		case *pb.SubscribeEvent_Frame:
			f := e.Frame
			frames++
			bytes += int64(len(f.GetPayload()))
			if f.GetReplay() {
				replay++
			}
			if f.GetKeyframe() {
				keys++
			}
			lastN = f.GetN()
		case *pb.SubscribeEvent_RecordingStarted:
			fmt.Printf("recording started: %s first_n=%d keyframe_n=%d\n", e.RecordingStarted.GetVideoPath(),
				e.RecordingStarted.GetFirstN(), e.RecordingStarted.GetKeyframeN())
		case *pb.SubscribeEvent_RecordingStopped:
			fmt.Printf("recording stopped: %s\n", e.RecordingStopped.GetReason())
		case *pb.SubscribeEvent_RecordingRejected:
			fmt.Printf("recording rejected: %s\n", e.RecordingRejected.GetReason())
		case *pb.SubscribeEvent_Interrupted:
			fmt.Printf("interrupted: %s\n", e.Interrupted.GetReason())
		}
		if time.Since(tick) >= time.Second {
			tick = time.Now()
			fmt.Printf("frames=%d replay=%d keyframes=%d bytes=%d last_n=%d\n", frames, replay, keys, bytes, lastN)
		}
	}
}

func gestureCmd(kind string, args []string) error {
	fs := flag.NewFlagSet(kind, flag.ExitOnError)
	socket := fs.String("socket", defaultSocket(), "Unix socket path")
	_ = fs.Parse(args)
	g, err := parseGesture(kind, fs.Args())
	if err != nil {
		return err
	}
	c, closer, err := dial(*socket)
	if err != nil {
		return err
	}
	defer closer()
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	st, err := c.Control(ctx)
	if err != nil {
		return err
	}
	send := func(id uint64, req *pb.ControlRequest) (*pb.ControlEvent, error) {
		req.RequestId = id
		if err := st.Send(req); err != nil {
			return nil, err
		}
		return st.Recv()
	}
	ev, err := send(1, &pb.ControlRequest{Op: &pb.ControlRequest_Open{Open: &pb.OpenLease{ClientName: "ggge-device " + kind, ClientPid: uint32(os.Getpid())}}})
	if err != nil {
		return err
	}
	if ev.GetGranted() == nil {
		return fmt.Errorf("lease not granted: %v", ev)
	}
	ev, err = send(2, &pb.ControlRequest{Op: &pb.ControlRequest_Gesture{Gesture: g}})
	if err != nil {
		return err
	}
	if e := ev.GetError(); e != nil {
		return errors.New(e.GetMessage())
	}
	d := ev.GetGestureDone()
	fmt.Printf("sent_ns=%d done_ns=%d took=%.1fms\n", d.GetHostSentNs(), d.GetHostDoneNs(),
		float64(d.GetHostDoneNs()-d.GetHostSentNs())/1e6)
	_, err = send(3, &pb.ControlRequest{Op: &pb.ControlRequest_Release{Release: &pb.Release{}}})
	return err
}

func parseGesture(kind string, a []string) (*pb.Gesture, error) {
	ints := func(n int) ([]int32, error) {
		if len(a) < n {
			return nil, fmt.Errorf("%s needs %d numbers", kind, n)
		}
		out := make([]int32, n)
		for i := range n {
			v, err := strconv.Atoi(a[i])
			if err != nil {
				return nil, err
			}
			out[i] = int32(v)
		}
		return out, nil
	}
	switch kind {
	case "tap":
		v, err := ints(2)
		if err != nil {
			return nil, err
		}
		return &pb.Gesture{Kind: &pb.Gesture_Tap{Tap: &pb.Tap{Point: &pb.Point{X: v[0], Y: v[1]}}}}, nil
	case "swipe":
		v, err := ints(4)
		if err != nil {
			return nil, err
		}
		if len(a) < 5 {
			return nil, errors.New("swipe needs a duration in seconds")
		}
		d, err := strconv.ParseFloat(a[4], 64)
		if err != nil {
			return nil, err
		}
		return &pb.Gesture{Kind: &pb.Gesture_Swipe{Swipe: &pb.Swipe{
			Start: &pb.Point{X: v[0], Y: v[1]}, End: &pb.Point{X: v[2], Y: v[3]}, DurationS: d}}}, nil
	case "key":
		if len(a) < 1 {
			return nil, errors.New("key needs a key code")
		}
		return &pb.Gesture{Kind: &pb.Gesture_Key{Key: &pb.Key{Code: a[0]}}}, nil
	}
	return nil, fmt.Errorf("unknown gesture %s", kind)
}

func forceRelease(args []string) error {
	fs := flag.NewFlagSet("force-release", flag.ExitOnError)
	socket := fs.String("socket", defaultSocket(), "Unix socket path")
	reason := fs.String("reason", "", "why the lease is forced")
	_ = fs.Parse(args)
	c, closer, err := dial(*socket)
	if err != nil {
		return err
	}
	defer closer()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	r, err := c.ForceRelease(ctx, &pb.ForceReleaseRequest{Reason: *reason})
	if err != nil {
		return err
	}
	if !r.GetReleased() {
		fmt.Println("no lease was held")
		return nil
	}
	fmt.Printf("released the lease of %s (pid %d)\n", r.GetPrevious().GetClientName(), r.GetPrevious().GetClientPid())
	return nil
}
