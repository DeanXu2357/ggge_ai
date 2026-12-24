from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field

import av
import cv2
import numpy as np

from ggge_ai_2.agent.clock import now
from ggge_ai_2.device.decode import H264Decoder
from ggge_ai_2.device.session import Packet
from ggge_ai_2.stream.contract import NO_DISPLACEMENT, Frame, Instant, Observation, StillWindow


@dataclass
class ServiceStream:
    """The frames of the device service, decoded in the reader thread of the session.

    The stream keeps only the newest decoded frame. It converts a frame to BGR only when
    'latest' returns it.
    """

    frame_timeout: float = 5.0
    still_seconds: float = 0.6
    diff_threshold: float = 2.0
    clock: Callable[[], float] = now
    _decoder: H264Decoder = field(default_factory=H264Decoder, init=False)
    _condition: threading.Condition = field(default_factory=threading.Condition, init=False)
    _newest: tuple[int, int, av.VideoFrame] | None = field(default=None, init=False)
    _returned: int = field(default=0, init=False)

    def on_packet(self, packet: Packet) -> None:
        frame = self._decoder.feed(packet)
        if frame is None:
            return
        with self._condition:
            self._newest = (packet.n, packet.host_capture_ns, frame)
            self._condition.notify_all()

    def on_interrupted(self) -> None:
        self._decoder.reset()

    def latest(self) -> Frame:
        with self._condition:
            if not self._condition.wait_for(self._has_newer, self.frame_timeout):
                raise TimeoutError(f"no new frame in {self.frame_timeout} s")
            assert self._newest is not None
            n, host_capture_ns, frame = self._newest
            self._returned = n
        return Frame(_bgr(frame), host_capture_ns / 1e9, n)

    def settled(self, after: Instant, deadline: Instant) -> Observation:
        start = self.clock()
        # Warning: displacement is always NO_DISPLACEMENT. The map camera tracking
        # is not built.
        frame = self.latest()
        run_start = frame
        while True:
            if frame.captured_at - run_start.captured_at >= self.still_seconds:
                still = StillWindow(run_start.captured_at, frame.captured_at, frame.seq)
                return Observation(frame, after, still, self.clock() - start, NO_DISPLACEMENT)
            checked_at = self.clock()
            if checked_at >= deadline:
                return Observation(frame, after, None, checked_at - start, NO_DISPLACEMENT)
            previous, frame = frame, self.latest()
            if not self._same_screen(previous, frame):
                run_start = frame

    def _same_screen(self, a: Frame, b: Frame) -> bool:
        diff = cv2.absdiff(_thumbnail(a.image), _thumbnail(b.image))
        return float(np.mean(diff)) < self.diff_threshold

    def _has_newer(self) -> bool:
        return self._newest is not None and self._newest[0] > self._returned


def _bgr(frame: av.VideoFrame) -> np.ndarray:
    # The phone marks its stream as YCgCo, which swscale cannot convert. The pixels are
    # BT.601 in the limited range: on a still screen, BT.601 differs from a lossless
    # screencap by a mean of 3.2 and BT.709 by 4.4.
    bgr = frame.reformat(
        format="bgr24",
        src_colorspace="ITU601",
        src_color_range="MPEG",
    )
    return bgr.to_ndarray()


def _thumbnail(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    return cv2.resize(gray, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
