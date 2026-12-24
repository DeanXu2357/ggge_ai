package adb

import (
	"context"
	"os"
	"path/filepath"
	"regexp"
	"testing"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/core"
)

const (
	props = `[ro.boot.qemu]: []
[ro.build.fingerprint]: [samsung/r9qzhx/r9q:12/SP1A.210812.016/G9900ZHU2BVA7:user/release-keys]
[ro.build.version.release]: [12]
[ro.build.version.sdk]: [31]
[ro.hardware]: [qcom]
[ro.kernel.qemu]: [0]
[ro.product.manufacturer]: [samsung]
[ro.product.model]: [SM-G9900]
`
	game = `Packages:
  Package [com.example.game] (1a2b3c):
    versionCode=26120900 minSdk=28 targetSdk=35
    versionName=2.9.0
    lastUpdateTime=2026-12-17 12:46:08
Hidden system packages:
  Package [com.example.game] (4d5e6f):
    versionCode=1 minSdk=28 targetSdk=35
    versionName=0.1
    lastUpdateTime=2020-01-01 00:00:00
`
)

// fakePhone gives a Runner whose adb answers each shell command from a file.
func fakePhone(t *testing.T, answers map[string]string) Runner {
	t.Helper()
	dir := t.TempDir()
	all := map[string]string{
		"getprop": props, "wm size": "Physical size: 1080x2340\n", "wm density": "Physical density: 480\n",
		"dumpsys package com.example.game": game,
	}
	for command, answer := range answers {
		all[command] = answer
	}
	for command, answer := range all {
		require.NoError(t, os.WriteFile(filepath.Join(dir, command), []byte(answer), 0o644))
	}
	path := filepath.Join(dir, "adb")
	script := "#!/bin/sh\n[ \"$1 $2 $3\" = '-s TEST shell' ] || exit 1\nshift 3\nexec cat \"" + dir + "/$*\"\n"
	require.NoError(t, os.WriteFile(path, []byte(script), 0o755))
	return Runner{Path: path, Serial: "TEST"}
}

func TestReadPhone(t *testing.T) {
	phone, err := PhoneReader{fakePhone(t, nil)}.ReadPhone(context.Background(), "com.example.game")

	require.NoError(t, err)
	require.Equal(t, core.Phone{
		Manufacturer: "samsung", Model: "SM-G9900", Hardware: "qcom",
		AndroidVersion: "12", AndroidSDK: 31,
		BuildFingerprint: "samsung/r9qzhx/r9q:12/SP1A.210812.016/G9900ZHU2BVA7:user/release-keys",
		Display:          core.Display{Width: 1080, Height: 2340, Density: 480},
		Game: core.Game{
			Package: "com.example.game", VersionName: "2.9.0", VersionCode: 26120900,
			UpdatedAt: "2026-12-17 12:46:08",
		},
	}, phone)
}

func TestReadPhoneFindsAnEmulator(t *testing.T) {
	for _, prop := range []string{"[ro.kernel.qemu]: [1]\n", "[ro.boot.qemu]: [1]\n"} {
		r := fakePhone(t, map[string]string{"getprop": props + prop})

		phone, err := PhoneReader{r}.ReadPhone(context.Background(), "com.example.game")

		require.NoError(t, err)
		require.True(t, phone.Emulator, prop)
	}
}

func TestReadPhoneGivesTheDisplayThatIsInUse(t *testing.T) {
	r := fakePhone(t, map[string]string{
		"wm size":    "Physical size: 1080x2340\nOverride size: 720x1560\n",
		"wm density": "Physical density: 480\nOverride density: 320\n",
	})

	phone, err := PhoneReader{r}.ReadPhone(context.Background(), "com.example.game")

	require.NoError(t, err)
	require.Equal(t, core.Display{Width: 720, Height: 1560, Density: 320}, phone.Display)
}

func TestReadPhoneWithoutTheGame(t *testing.T) {
	r := fakePhone(t, map[string]string{
		"dumpsys package com.example.other": "Unable to find package: com.example.other\n",
	})

	_, err := PhoneReader{r}.ReadPhone(context.Background(), "com.example.other")

	require.ErrorIs(t, err, core.ErrNoGame)
}

// The package goes into a command of the phone shell.
func TestReadPhoneRefusesAPackageThatIsNotAName(t *testing.T) {
	for _, name := range []string{"", "game", "com.example.game;reboot", "com.example.game $(id)", "-a.b", "com.example.game\nreboot"} {
		_, err := PhoneReader{Runner{Path: "/bin/false"}}.ReadPhone(context.Background(), name)

		require.ErrorIs(t, err, core.ErrBadPackage, name)
	}
}

func TestReadPhoneRefusesAnEmptyProperty(t *testing.T) {
	for _, name := range []string{
		"ro.product.manufacturer", "ro.product.model", "ro.hardware",
		"ro.build.version.release", "ro.build.version.sdk", "ro.build.fingerprint",
	} {
		empty := regexp.MustCompile(`(?m)^\[`+regexp.QuoteMeta(name)+`\]: .*$`).ReplaceAllString(props, "["+name+"]: []")
		r := fakePhone(t, map[string]string{"getprop": empty})

		_, err := PhoneReader{r}.ReadPhone(context.Background(), "com.example.game")

		require.ErrorContains(t, err, name)
	}
}

func TestReadPhoneGivesTheErrorOfAdb(t *testing.T) {
	_, err := PhoneReader{Runner{Path: "/bin/false", Serial: "TEST"}}.ReadPhone(context.Background(), "com.example.game")

	require.ErrorContains(t, err, "getprop")
}

func TestReadPhoneRefusesAnAnswerThatItCannotRead(t *testing.T) {
	for command, answer := range map[string]string{
		"getprop": "", "wm size": "no display\n", "wm density": "\n",
		"dumpsys package com.example.game": "    versionName=2.9.0\n",
	} {
		_, err := PhoneReader{fakePhone(t, map[string]string{command: answer})}.ReadPhone(context.Background(), "com.example.game")

		require.Error(t, err, command)
	}
}
