package core

func (d *Device) ReplayLen() int {
	return d.hub.ReplayLen()
}

func (s *Subscription) DoneChan() <-chan struct{} {
	return s.done
}
