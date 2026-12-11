package adb

import (
	"context"
	"strconv"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/clock"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const inputTimeout = 15 * time.Second

// InputInjector sends gestures with 'adb shell input'. It is the fallback
// for the scrcpy injection.
type InputInjector struct {
	Runner Runner
	Clock  clock.Clock
}

func (i InputInjector) Inject(ctx context.Context, g link.Gesture) (link.Injected, error) {
	args := []string{"shell", "input"}
	switch g := g.(type) {
	case link.Tap:
		args = append(args, "tap", itoa(g.X), itoa(g.Y))
	case link.Swipe:
		args = append(args, "swipe", itoa(g.X1), itoa(g.Y1), itoa(g.X2), itoa(g.Y2),
			strconv.FormatInt(g.Duration.Milliseconds(), 10))
	case link.Key:
		args = append(args, "keyevent", itoa(g.Code))
	}
	sent := i.Clock.Now()
	// Warning: do not retry a gesture after a timeout. The phone can have
	// run it already.
	_, err := i.Runner.Run(ctx, inputTimeout, args...)
	done := i.Clock.Now()
	return link.Injected{SentNs: sent, DoneNs: done}, err
}

func itoa(v int32) string { return strconv.FormatInt(int64(v), 10) }
