package clock

import (
	"sync"
	"time"
)

// Fake is a clock that moves only when a test calls Advance.
type Fake struct {
	mu  sync.Mutex
	now int64
}

func NewFake(start int64) *Fake {
	return &Fake{now: start}
}

func (c *Fake) Now() int64 {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.now
}

// Advance moves the clock by d.
func (c *Fake) Advance(d time.Duration) {
	c.mu.Lock()
	c.now += int64(d)
	c.mu.Unlock()
}
