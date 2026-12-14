package clock

import (
	"sync"
	"time"
)

// Fake is a clock that moves only when a test calls Advance.
type Fake struct {
	mu   sync.Mutex
	now  int64
	wall time.Time
}

func NewFake(start int64, wall time.Time) *Fake {
	return &Fake{now: start, wall: wall}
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

// Advance moves the clock by d.
func (c *Fake) Advance(d time.Duration) {
	c.mu.Lock()
	c.now += int64(d)
	c.wall = c.wall.Add(d)
	c.mu.Unlock()
}
