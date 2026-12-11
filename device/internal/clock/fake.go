package clock

import (
	"sort"
	"sync"
	"time"
)

// Fake is a clock that moves only when a test calls Advance.
type Fake struct {
	mu     sync.Mutex
	now    int64
	wall   time.Time
	timers []*fakeTimer
}

func NewFake(start int64, wall time.Time) *Fake {
	return &Fake{now: start, wall: wall}
}

type fakeTimer struct {
	clock   *Fake
	at      int64
	f       func()
	stopped bool
}

func (t *fakeTimer) Stop() bool {
	t.clock.mu.Lock()
	defer t.clock.mu.Unlock()
	was := !t.stopped
	t.stopped = true
	return was
}

func (c *Fake) Now() int64 {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

func (c *Fake) Wall() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.wall
}

func (c *Fake) AfterFunc(d time.Duration, f func()) Timer {
	c.mu.Lock()
	defer c.mu.Unlock()
	t := &fakeTimer{clock: c, at: c.now + int64(d), f: f}
	c.timers = append(c.timers, t)
	return t
}

// Advance moves the clock and runs, in time order, each timer that is due.
func (c *Fake) Advance(d time.Duration) {
	c.mu.Lock()
	c.now += int64(d)
	c.wall = c.wall.Add(d)
	var due []*fakeTimer
	var rest []*fakeTimer
	for _, t := range c.timers {
		switch {
		case t.stopped:
		case t.at <= c.now:
			t.stopped = true
			due = append(due, t)
		default:
			rest = append(rest, t)
		}
	}
	c.timers = rest
	c.mu.Unlock()
	sort.Slice(due, func(i, j int) bool { return due[i].at < due[j].at })
	for _, t := range due {
		t.f()
	}
}
