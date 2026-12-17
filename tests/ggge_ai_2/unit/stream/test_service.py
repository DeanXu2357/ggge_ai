from __future__ import annotations

import threading
import time

import pytest

from ggge_ai_2.stream.service import ServiceStream
from tests.ggge_ai_2.unit.device.h264 import encode, gray, yuv_round_trip


def small(shade: int):
    return gray(shade, width=320, height=240)


def test_latest_gives_the_service_number_and_time():
    stream = ServiceStream()
    for packet in encode([small(10), small(20), small(30)], first_ns=5_000_000_000):
        stream.on_packet(packet)

    frame = stream.latest()

    assert frame.seq == 4
    assert frame.captured_at == pytest.approx(5.0 + 2 * 0.033)
    assert frame.image.shape == (240, 320, 3)


def test_latest_waits_for_a_newer_frame():
    config, first, second = encode([small(10), small(90)])
    stream = ServiceStream()
    stream.on_packet(config)
    stream.on_packet(first)
    assert stream.latest().seq == 2

    def feed_later() -> None:
        time.sleep(0.1)
        stream.on_packet(second)

    threading.Thread(target=feed_later).start()

    assert stream.latest().seq == 3


def test_latest_raises_when_no_newer_frame_comes():
    config, first = encode([small(10)])
    stream = ServiceStream(frame_timeout=0.1)
    stream.on_packet(config)
    stream.on_packet(first)
    stream.latest()

    with pytest.raises(TimeoutError):
        stream.latest()


def test_only_the_newest_frame_is_kept_while_nobody_reads():
    packets = encode([small(i % 250) for i in range(200)])
    stream = ServiceStream()
    slowest = 0.0
    for packet in packets:
        started = time.monotonic()
        stream.on_packet(packet)
        slowest = max(slowest, time.monotonic() - started)

    assert slowest < 0.05
    assert stream.latest().seq == packets[-1].n


def test_latest_after_interrupted_gives_the_new_phone_session():
    stream = ServiceStream()
    for packet in encode([small(10), small(20)]):
        stream.on_packet(packet)

    stream.on_interrupted()
    for packet in encode([small(200)], first_n=10):
        stream.on_packet(packet)

    assert stream.latest().seq == 11


def feed_in_background(stream: ServiceStream, packets, interval: float = 0.02) -> threading.Thread:
    def feed() -> None:
        for packet in packets:
            stream.on_packet(packet)
            time.sleep(interval)

    thread = threading.Thread(target=feed, daemon=True)
    thread.start()
    return thread


def test_settled_returns_a_still_window_when_the_frames_do_not_change():
    stream = ServiceStream(still_seconds=0.1)
    feed_in_background(stream, encode([small(50)] * 20, step_ns=20_000_000))

    observation = stream.settled(after=0.0, deadline=time.monotonic() + 5.0)

    assert observation.still is not None
    assert observation.still.until - observation.still.since >= 0.1
    assert observation.still.frame_seq == observation.frame.seq


def test_settled_gives_no_still_window_at_the_deadline_when_the_frames_change():
    stream = ServiceStream(still_seconds=10.0)
    shades = [small(0 if i % 2 else 250) for i in range(40)]
    feed_in_background(stream, encode(shades, step_ns=20_000_000))

    observation = stream.settled(after=0.0, deadline=time.monotonic() + 0.3)

    assert observation.still is None


def test_latest_reads_a_stream_marked_ycgco_as_bt601():
    stream = ServiceStream()
    for packet in encode([small(100)], colormatrix="YCgCo"):
        stream.on_packet(packet)

    image = stream.latest().image

    assert abs(float(image.mean()) - float(yuv_round_trip(small(100)).mean())) < 1
