package core

import (
	"context"
	"errors"
)

var (
	ErrBadPackage = errors.New("not an Android package name")
	ErrNoGame     = errors.New("the phone does not have the package")
)

// Phone is what the phone tells about itself and about the game.
type Phone struct {
	// Emulator is true when the phone says that it is an emulator. It can be
	// false on an emulator that hides itself.
	Emulator         bool
	Manufacturer     string
	Model            string
	Hardware         string
	AndroidVersion   string
	AndroidSDK       uint32
	BuildFingerprint string
	Display          Display
	Game             Game
}

// Display is the display in the natural orientation of the phone.
type Display struct{ Width, Height, Density uint32 }

type Game struct {
	Package     string
	VersionName string
	VersionCode int64
	UpdatedAt   string // local time of the phone
}

// PhoneReader asks the phone at each call. It needs no phone session.
type PhoneReader interface {
	// ReadPhone returns ErrBadPackage or ErrNoGame when gamePackage is the
	// cause, and a different error when the phone gives no usable answer.
	ReadPhone(ctx context.Context, gamePackage string) (Phone, error)
}
