package phonesession

// offsetEstimator estimates device time minus host time from the packets.
// For each packet, device capture minus host receive is the offset minus
// the transfer latency. The largest value in a window has the smallest
// latency, so it is the best estimate. It is still late by that latency.
type offsetEstimator struct {
	window int64
	// samples is a monotonic deque: values decrease from front to back.
	samples []offsetSample
}

type offsetSample struct {
	hostNs int64
	value  int64
}

func (e *offsetEstimator) add(hostNs, value int64) int64 {
	for len(e.samples) > 0 && e.samples[len(e.samples)-1].value <= value {
		e.samples = e.samples[:len(e.samples)-1]
	}
	e.samples = append(e.samples, offsetSample{hostNs, value})
	for len(e.samples) > 1 && e.samples[0].hostNs < hostNs-e.window {
		e.samples = e.samples[1:]
	}
	return e.samples[0].value
}

func (e *offsetEstimator) reset() { e.samples = nil }
