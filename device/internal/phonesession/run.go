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

// run holds a phone session for each control session in turn, until ctx
// ends.
func (ps *Session) run(ctx context.Context, connector link.Connector) {
	for {
		cs, ok := ps.waitOwner(ctx)
		if !ok {
			return
		}
		ps.hold(connector, cs)
	}
}

// waitOwner is false when ctx ends before a control session opens.
func (ps *Session) waitOwner(ctx context.Context) (*controlSession, bool) {
	for {
		ps.mu.Lock()
		cs := ps.cur
		ps.mu.Unlock()
		if cs != nil {
			return cs, true
		}
		select {
		case <-ps.wake:
		case <-ctx.Done():
			return nil, false
		}
	}
}

// hold connects to the phone for cs, and connects again each time the
// phone session ends, until cs ends. Close ends cs, so hold needs no other
// context.
func (ps *Session) hold(connector link.Connector, cs *controlSession) {
	ctx := cs.ctx
	retry := backoff{next: firstBackoff}
	for {
		l, err := connector.Connect(ctx)
		if err != nil {
			if ctx.Err() != nil {
				return
			}
			ps.log.Warn("connect to the phone", "err", err, "retry_in", retry.next)
			ps.setState(cs, core.PhoneRetrying)
			if !retry.wait(ctx) {
				return
			}
			continue
		}

		started := time.Now()
		reason := ps.serve(ctx, cs, l)
		if ctx.Err() != nil {
			return
		}
		ps.log.Warn("phone session ended", "reason", reason)
		ps.setState(cs, core.PhoneRetrying)
		ps.interrupt(cs, reason)

		if time.Since(started) >= healthyLink {
			retry.reset()
		} else if !retry.wait(ctx) {
			return
		}
	}
}

// serve sends the packets of l to cs until l or cs ends, and gives the
// cause of the end.
func (ps *Session) serve(ctx context.Context, cs *controlSession, l link.Link) string {
	// Close the link when cs ends, so that the server on the phone ends and
	// the adb forward is removed.
	stop := context.AfterFunc(ctx, func() { l.Close() })
	defer stop()
	if ps.setLink(cs, l) {
		ps.log.Info("phone session started", "codec", l.Codec())
		for p := range l.Packets() {
			if !ps.publish(cs, l.Codec(), p) {
				break
			}
		}
	}
	ps.clearLink(l)
	l.Close()
	if err := l.Err(); err != nil {
		return err.Error()
	}
	return "the phone session ended"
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
