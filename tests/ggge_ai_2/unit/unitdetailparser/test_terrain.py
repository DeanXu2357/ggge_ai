from __future__ import annotations

import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, UnitDetailReading
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import Case, cases, load_image

ADAPTABILITY = [case for case in cases() if case.terrain_adaptability is not None]
LABELS = [case for case in cases() if case.faction_label is not None]


def _parse(case: Case, block: ReadingBlock) -> UnitDetailReading:
    frame = Frame(load_image(case), captured_at=0.0, seq=0)
    return OpenCvUnitDetailParser().parse(frame, frozenset({block}))


@pytest.mark.parametrize("case", ADAPTABILITY, ids=[case.id for case in ADAPTABILITY])
def test_reads_the_grades_and_the_current_terrain(case: Case) -> None:
    reading = _parse(case, ReadingBlock.TERRAIN_ADAPTABILITY)

    found = reading.terrain_adaptability
    assert found is not None and found.current is not None
    assert {
        "grades": {terrain.value: grade for terrain, grade in found.grades.items()},
        "current": found.current.value,
    } == case.terrain_adaptability
    assert reading.unmatched == ()


@pytest.mark.parametrize("case", LABELS, ids=[case.id for case in LABELS])
def test_reads_the_faction_label(case: Case) -> None:
    reading = _parse(case, ReadingBlock.FACTION_LABEL)

    assert reading.faction_label is not None
    assert reading.faction_label.value == case.faction_label
