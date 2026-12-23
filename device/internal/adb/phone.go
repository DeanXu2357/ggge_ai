package adb

import (
	"context"
	"fmt"
	"regexp"
	"strconv"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/core"
)

const phoneTimeout = 5 * time.Second

var (
	packageName = regexp.MustCompile(`^[A-Za-z]\w*(\.[A-Za-z]\w*)+$`)
	property    = regexp.MustCompile(`(?m)^\[(.+?)\]: \[(.*)\]\r?$`)
	displaySize = regexp.MustCompile(`(?m)^(?:Physical|Override) size: (\d+)x(\d+)`)
	density     = regexp.MustCompile(`(?m)^(?:Physical|Override) density: (\d+)`)
	versionName = regexp.MustCompile(`(?m)^\s*versionName=(\S+)`)
	versionCode = regexp.MustCompile(`(?m)^\s*versionCode=(\d+)`)
	updateTime  = regexp.MustCompile(`(?m)^\s*lastUpdateTime=(.+?)\s*$`)
)

// PhoneReader reads the facts of the phone with adb shell commands.
type PhoneReader struct{ Runner Runner }

func (r PhoneReader) ReadPhone(ctx context.Context, gamePackage string) (core.Phone, error) {
	// The name becomes a part of a command of the phone shell.
	if !packageName.MatchString(gamePackage) {
		return core.Phone{}, fmt.Errorf("%w: %q", core.ErrBadPackage, gamePackage)
	}
	var phone core.Phone
	for _, read := range []func(context.Context) error{
		func(ctx context.Context) error { return r.readProperties(ctx, &phone) },
		func(ctx context.Context) error { return r.readDisplay(ctx, &phone.Display) },
		func(ctx context.Context) error { return r.readGame(ctx, gamePackage, &phone.Game) },
	} {
		if err := read(ctx); err != nil {
			return core.Phone{}, err
		}
	}
	return phone, nil
}

func (r PhoneReader) shell(ctx context.Context, args ...string) (string, error) {
	out, err := r.Runner.Run(ctx, phoneTimeout, append([]string{"shell"}, args...)...)
	return string(out), err
}

func (r PhoneReader) readProperties(ctx context.Context, phone *core.Phone) error {
	out, err := r.shell(ctx, "getprop")
	if err != nil {
		return err
	}
	props := map[string]string{}
	for _, m := range property.FindAllStringSubmatch(out, -1) {
		props[m[1]] = m[2]
	}
	var sdk string
	for name, field := range map[string]*string{
		"ro.product.manufacturer":  &phone.Manufacturer,
		"ro.product.model":         &phone.Model,
		"ro.hardware":              &phone.Hardware,
		"ro.build.version.release": &phone.AndroidVersion,
		"ro.build.version.sdk":     &sdk,
		"ro.build.fingerprint":     &phone.BuildFingerprint,
	} {
		if *field = props[name]; *field == "" {
			return fmt.Errorf("getprop gives no %s", name)
		}
	}
	phone.Emulator = props["ro.kernel.qemu"] == "1" || props["ro.boot.qemu"] == "1"
	phone.AndroidSDK, err = number(sdk)
	return err
}

// readDisplay takes the last line of each answer, because an override comes
// after the physical value and is the one in use.
func (r PhoneReader) readDisplay(ctx context.Context, display *core.Display) error {
	size, err := r.shell(ctx, "wm", "size")
	if err != nil {
		return err
	}
	sizes := displaySize.FindAllStringSubmatch(size, -1)
	if len(sizes) == 0 {
		return fmt.Errorf("wm size gives no size: %q", size)
	}
	if display.Width, err = number(sizes[len(sizes)-1][1]); err != nil {
		return err
	}
	if display.Height, err = number(sizes[len(sizes)-1][2]); err != nil {
		return err
	}
	dots, err := r.shell(ctx, "wm", "density")
	if err != nil {
		return err
	}
	densities := density.FindAllStringSubmatch(dots, -1)
	if len(densities) == 0 {
		return fmt.Errorf("wm density gives no density: %q", dots)
	}
	display.Density, err = number(densities[len(densities)-1][1])
	return err
}

// readGame takes the first match of each value. A later match is the system
// image of a package that has an update.
func (r PhoneReader) readGame(ctx context.Context, name string, game *core.Game) error {
	out, err := r.shell(ctx, "dumpsys", "package", name)
	if err != nil {
		return err
	}
	version := versionName.FindStringSubmatch(out)
	if version == nil {
		return fmt.Errorf("%w: %s", core.ErrNoGame, name)
	}
	code, updated := versionCode.FindStringSubmatch(out), updateTime.FindStringSubmatch(out)
	if code == nil || updated == nil {
		return fmt.Errorf("dumpsys package %s gives no versionCode or no lastUpdateTime", name)
	}
	number, err := strconv.ParseInt(code[1], 10, 64)
	if err != nil {
		return err
	}
	*game = core.Game{Package: name, VersionName: version[1], VersionCode: number, UpdatedAt: updated[1]}
	return nil
}

func number(s string) (uint32, error) {
	n, err := strconv.ParseUint(s, 10, 32)
	return uint32(n), err
}
