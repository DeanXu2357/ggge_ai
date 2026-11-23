import json
from dataclasses import asdict

import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import Case, cases, load_image

RULED = [case for case in cases() if case.unit_detail is not None]


def _frame(case: Case) -> Frame:
    return Frame(load_image(case), captured_at=0.0, seq=case.index)


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_ruled_numbers(case: Case) -> None:
    assert case.unit_detail is not None
    shown = frozenset(block for block in ReadingBlock if case.unit_detail[block.value] is not None)

    reading = OpenCvUnitDetailParser().parse(_frame(case), shown)

    assert json.loads(json.dumps(asdict(reading))) == case.unit_detail


def test_reads_only_the_given_blocks() -> None:
    tab = next(case for case in RULED if case.screen == "unit_detail_state")

    reading = OpenCvUnitDetailParser().parse(_frame(tab), frozenset({ReadingBlock.TOTAL_POWER}))

    assert reading.total_power is not None
    assert (reading.mech_parameters, reading.pilot_parameters) == (None, None)
