from __future__ import annotations

import logging
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import TracebackType

import cv2

from ggge_ai_2.stream.contract import Frame

log = logging.getLogger(__name__)

INDEX = "frames.csv"
# Level 1 writes a frame in about 75 ms. Higher levels save little space on game frames.
PNG_COMPRESSION = 1


def frame_name(frame_seq: int) -> str:
    return f"{frame_seq:06d}.png"


class FrameFiles:
    """Write the frames of a run without loss, as '<seq>.png'.

    'keep_read' writes a frame that the interpreter reads to 'stream/', and its capture time to
    'stream/frames.csv'. 'save_frame' puts a frame in 'frames/'. A frame in both directories is
    one file with two hard links, so it uses its disk space once, and each directory stays
    whole when the other one is deleted.

    One worker thread writes the files, so the caller does not wait for the disk, and a frame
    is written before it is linked. Leave the 'with' block to write the remaining frames.
    """

    def __init__(self, run_dir: Path) -> None:
        self.stream = run_dir / "stream"
        self.frames = run_dir / "frames"
        self._read: set[int] = set()
        self._saved: set[int] = set()
        self._written: set[int] = set()
        self._writer = ThreadPoolExecutor(max_workers=1)
        self.frames.mkdir(parents=True, exist_ok=True)

    def __enter__(self) -> FrameFiles:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self._writer.shutdown(wait=True)

    def keep_read(self, frame: Frame) -> None:
        self._submit(self._write_read, frame, self._read)

    def save_frame(self, frame: Frame) -> None:
        self._submit(self._link_or_write, frame, self._saved)

    def _submit(self, write: Callable[[Frame], None], frame: Frame, done: set[int]) -> None:
        if frame.seq in done:
            return
        done.add(frame.seq)
        self._writer.submit(self._logged, write, frame)

    def _logged(self, write: Callable[[Frame], None], frame: Frame) -> None:
        # The worker keeps an exception in a future that nobody reads, so the failure is
        # logged here.
        try:
            write(frame)
        except Exception:
            log.exception("frame not kept", extra={"frame_seq": frame.seq})

    def _write_read(self, frame: Frame) -> None:
        index_path = self.stream / INDEX
        if not index_path.exists():
            self.stream.mkdir(exist_ok=True)
            index_path.write_text("seq,captured_at\n")
        _write_png(self.stream / frame_name(frame.seq), frame)
        self._written.add(frame.seq)
        with index_path.open("a") as index:
            index.write(f"{frame.seq},{frame.captured_at}\n")

    def _link_or_write(self, frame: Frame) -> None:
        name = frame_name(frame.seq)
        if frame.seq in self._written:
            try:
                os.link(self.stream / name, self.frames / name)
                return
            except OSError:
                log.warning("frame not linked", extra={"frame_seq": frame.seq})
        _write_png(self.frames / name, frame)


def _write_png(path: Path, frame: Frame) -> None:
    if not cv2.imwrite(str(path), frame.image, [cv2.IMWRITE_PNG_COMPRESSION, PNG_COMPRESSION]):
        raise OSError("cv2.imwrite returned False")
