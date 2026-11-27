from __future__ import annotations

import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import BlocksNotShown, ReadingBlock, UnitDetailReading
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import (
    DraftedCase,
    cases,
    drafted_cases,
    load_drafted_image,
    load_image,
)

LISTS = [case for case in drafted_cases() if case.mech_property_list is not None]
SLOTS = [case for case in drafted_cases() if case.mech_property_slot is not None]
ROWS = 4


def _parse(case: DraftedCase, block: ReadingBlock) -> UnitDetailReading:
    frame = Frame(load_drafted_image(case), captured_at=0.0, seq=0)
    return OpenCvUnitDetailParser().parse(frame, frozenset({block}))


@pytest.mark.parametrize("case", LISTS, ids=[case.id for case in LISTS])
def test_reads_the_whole_rows_of_the_mech_property_list(case: DraftedCase) -> None:
    listing = _parse(case, ReadingBlock.MECH_PROPERTY_LIST).mech_property_list

    assert listing is not None and case.mech_property_list is not None
    drafted = case.mech_property_list
    assert listing.cut == drafted["cut"]
    assert len(listing.rows) == len(drafted["rows"])
    for row, d in zip(listing.rows, drafted["rows"], strict=True):
        assert abs(row.top - d["top"]) <= ROWS and abs(row.bottom - d["bottom"]) <= ROWS
        assert row.icon.shape[:2] == pytest.approx((128, 128), abs=4)
        assert row.name.image.shape[0] >= 30
        assert row.description.image.shape[0] >= 60


@pytest.mark.parametrize("case", SLOTS, ids=[case.id for case in SLOTS])
def test_reads_whether_the_mech_property_slot_shows_an_icon(case: DraftedCase) -> None:
    assert _parse(case, ReadingBlock.MECH_PROPERTY_SLOT).mech_property_slot is (
        case.mech_property_slot
    )


@pytest.mark.parametrize("name", ["map20261112_000035.png", "map20261112_000037.png"])
def test_reads_the_filled_slot_of_the_labeled_summaries(name: str) -> None:
    case = next(case for case in cases() if case.file == name)
    frame = Frame(load_image(case), captured_at=0.0, seq=0)

    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.MECH_PROPERTY_SLOT}))

    assert reading.mech_property_slot is True


@pytest.mark.parametrize(
    ("name", "block"),
    [
        ("summary_0", ReadingBlock.MECH_PROPERTY_LIST),
        ("device_open", ReadingBlock.MECH_PROPERTY_SLOT),
    ],
)
def test_a_frame_without_the_block_raises_blocks_not_shown(name: str, block: ReadingBlock) -> None:
    case = next(case for case in drafted_cases() if case.id.endswith(name))

    with pytest.raises(BlocksNotShown):
        _parse(case, block)
