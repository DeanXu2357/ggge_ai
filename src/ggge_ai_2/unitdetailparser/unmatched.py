from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailParser, UnitDetailReading

log = logging.getLogger(__name__)


class FrameSink(Protocol):
    def save_frame(self, frame: Frame) -> None: ...


# The templates hold only the glyphs of the ruled frames. The saved frames of a run go to
# the ruling of new cases, so that the next run reads the new glyphs.
@dataclass(frozen=True)
class UnmatchedFrameSaver:
    inner: UnitDetailParser
    frames: FrameSink

    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        reading = self.inner.parse(frame, blocks)
        if reading.unmatched:
            log.warning(
                "unmatched glyphs",
                extra={"frame_seq": frame.seq, "fields": list(reading.unmatched)},
            )
            self.frames.save_frame(frame)
        return reading
