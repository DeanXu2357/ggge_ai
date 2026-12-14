package core

func (d *Device) CachedLen() int {
	c, _ := d.hub.Cached()
	return len(c)
}

func (s *Subscription) DoneChan() <-chan struct{} {
	return s.done
}
