import logging

import numpy as np
import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailReading
from ggge_ai_2.unitdetailparser.unmatched import UnmatchedFrameSaver

FRAME = Frame(np.zeros((4, 4, 3), np.uint8), captured_at=0.0, seq=7)
PARTIAL = UnitDetailReading(91016, None, None, None, None, unmatched=("mech_parameters.hp",))
WHOLE = UnitDetailReading(91016, None, None, None, None)


class FakeParser:
    def __init__(self, reading: UnitDetailReading) -> None:
        self.reading = reading

    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        return self.reading


class MockSink:
    def __init__(self) -> None:
        self.saved: list[int] = []

    def save_frame(self, frame: Frame) -> None:
        self.saved.append(frame.seq)


def test_unmatched_glyphs_log_and_save_the_frame_and_give_the_reading(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = MockSink()
    parser = UnmatchedFrameSaver(FakeParser(PARTIAL), sink)

    with caplog.at_level(logging.WARNING):
        reading = parser.parse(FRAME, frozenset(ReadingBlock))

    assert reading is PARTIAL
    assert sink.saved == [7]
    assert [(record.getMessage(), record.__dict__["fields"]) for record in caplog.records] == [
        ("unmatched glyphs", ["mech_parameters.hp"])
    ]


def test_a_reading_without_unmatched_glyphs_saves_nothing() -> None:
    sink = MockSink()

    UnmatchedFrameSaver(FakeParser(WHOLE), sink).parse(FRAME, frozenset(ReadingBlock))

    assert sink.saved == []
