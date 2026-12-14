package phonesession

import (
	"context"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/core"
	"github.com/DeanXu2357/ggge_ai/device/internal/link"
)

const (
	firstBackoff = time.Second
	maxBackoff   = 30 * time.Second
	// A link that ends sooner counts as a failed connect. Thus a phone
	// server that stops just after it starts gets a growing delay too.
	healthyLink = maxBackoff
)

// run connects to the phone again each time the link ends, until ctx ends.
// It closes Events when it returns.
func (ps *Session) run(ctx context.Context, connector link.Connector) {
	defer close(ps.events)
	retry := backoff{next: firstBackoff}
	for {
		l, ok := ps.connect(ctx, connector, &retry)
		if !ok {
			return
		}

		started := time.Now()
		reason := ps.serve(ctx, l)

		if ctx.Err() != nil {
			ps.log.Info("phone session stopped")
			return
		}
		ps.log.Warn("phone session ended", "reason", reason)
		ps.emit(ctx, core.PhoneEvent{Interrupted: reason})

		if time.Since(started) >= healthyLink {
			retry.reset()
		} else if !retry.wait(ctx) {
			return
		}
	}
}

// connect is false when ctx ends before a link comes.
func (ps *Session) connect(ctx context.Context, connector link.Connector, retry *backoff) (link.Link, bool) {
	for {
		l, err := connector.Connect(ctx)
		if err == nil {
			return l, true
		}
		if ctx.Err() != nil {
			return nil, false
		}
		ps.log.Warn("connect to the phone", "err", err, "retry_in", retry.next)
		if !retry.wait(ctx) {
			return nil, false
		}
	}
}

// serve sends the packets of l until l or ctx ends, and gives the cause of
// the end.
func (ps *Session) serve(ctx context.Context, l link.Link) string {
	ps.log.Info("phone session started", "codec", l.Codec())
	ps.setLink(l)
	// Close the link when the service stops, so that the server on the
	// phone ends and the adb forward is removed.
	stop := context.AfterFunc(ctx, func() { l.Close() })
	defer stop()
	for p := range l.Packets() {
		if !ps.emit(ctx, core.PhoneEvent{Codec: l.Codec(), Packet: &p}) {
			break
		}
	}
	ps.clearLink(l)
	l.Close()
	if err := l.Err(); err != nil {
		return err.Error()
	}
	return "the phone session ended"
}

func (ps *Session) emit(ctx context.Context, ev core.PhoneEvent) bool {
	// select picks a random case when both are ready. Check ctx first, so
	// that no event goes out after Close.
	if ctx.Err() != nil {
		return false
	}
	select {
	case ps.events <- ev:
		return true
	case <-ctx.Done():
		return false
	}
}

type backoff struct{ next time.Duration }

// wait waits for the current delay, then doubles the delay up to
// maxBackoff. It is false when ctx ends first.
func (b *backoff) wait(ctx context.Context) bool {
	t := time.NewTimer(b.next)
	defer t.Stop()
	b.next = min(b.next*2, maxBackoff)
	select {
	case <-ctx.Done():
		return false
	case <-t.C:
		return true
	}
}

func (b *backoff) reset() { b.next = firstBackoff }
