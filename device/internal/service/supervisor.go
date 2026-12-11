package service

import (
	"context"
	"time"

	"github.com/DeanXu2357/ggge_ai/device/internal/lease"
)

const (
	firstBackoff = time.Second
	maxBackoff   = 30 * time.Second
)

// Run connects to the phone and publishes its packets until ctx ends. When
// the phone session ends, it ends the lease, interrupts the subscribers, and
// connects again with a growing delay.
func (s *Service) Run(ctx context.Context) {
	backoff := firstBackoff
	for ctx.Err() == nil {
		l, err := s.connector.Connect(ctx)
		if err != nil {
			s.log.Warn("connect to the phone", "err", err, "retry_in", backoff)
			if !wait(ctx, backoff) {
				return
			}
			backoff = min(backoff*2, maxBackoff)
			continue
		}
		backoff = firstBackoff
		s.log.Info("phone session started", "codec", l.Codec())
		s.setLink(l)
		// Close the session when the service stops, so that the server on the
		// phone ends and the adb forward is removed.
		stop := context.AfterFunc(ctx, func() { l.Close() })
		for p := range l.Packets() {
			if p.Width != 0 {
				s.setSize(p.Width, p.Height)
			}
			s.hub.Publish(l.Codec(), p)
		}
		reason := "the phone session ended"
		if err := l.Err(); err != nil {
			reason = err.Error()
		}
		s.log.Warn("phone session ended", "reason", reason)
		stop()
		s.setLink(nil)
		l.Close()
		s.leases.End(lease.DeviceLost)
		s.hub.Interrupt(reason)
	}
}

func wait(ctx context.Context, d time.Duration) bool {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-t.C:
		return true
	}
}
