// Command ggge-device runs the device service and talks to it.
//
//	ggge-device serve --serial R5CRC37JBYJ --scrcpy-server device/third_party/scrcpy-server
//	ggge-device status
//	ggge-device watch --seconds 10 --record
//	ggge-device tap 1170 540
//	ggge-device swipe 600 540 1600 540 0.5
//	ggge-device key KEYCODE_BACK
//	ggge-device force-release --reason stuck
package main

import (
	"fmt"
	"os"
	"path/filepath"
)

func defaultSocket() string {
	if dir := os.Getenv("XDG_RUNTIME_DIR"); dir != "" {
		return filepath.Join(dir, "ggge-device.sock")
	}
	return "/tmp/ggge-device.sock"
}

func main() {
	if len(os.Args) < 2 {
		usage()
	}
	cmd, args := os.Args[1], os.Args[2:]
	var err error
	switch cmd {
	case "serve":
		err = serve(args)
	case "status":
		err = statusCmd(args)
	case "watch":
		err = watch(args)
	case "tap", "swipe", "key":
		err = gestureCmd(cmd, args)
	case "force-release":
		err = forceRelease(args)
	default:
		usage()
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "ggge-device:", err)
		os.Exit(1)
	}
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: ggge-device serve|status|watch|tap|swipe|key|force-release [flags]")
	os.Exit(2)
}
