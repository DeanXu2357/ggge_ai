import json
from dataclasses import asdict

import cv2
import numpy as np
import pytest

from ggge_ai_2.screenmodel.screens import blinking_blocks
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser import glyphs
from ggge_ai_2.unitdetailparser.contract import BlocksNotShown, ReadingBlock
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.unitdetailparser.shown import block_shifts
from ggge_ai_2.unitdetailparser.tabs import MECH_LEVEL
from tests.ggge_ai_2.dataset import Case, cases, load_image

RULED = [case for case in cases() if case.unit_detail is not None]


def _frame(case: Case) -> Frame:
    return Frame(load_image(case), captured_at=0.0, seq=case.index)


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_ruled_numbers(case: Case) -> None:
    assert case.unit_detail is not None
    shown = frozenset(
        block for block in ReadingBlock if case.unit_detail.get(block.value) is not None
    )

    reading = OpenCvUnitDetailParser().parse(_frame(case), shown)

    read = json.loads(json.dumps(asdict(reading)))
    assert read.pop("unmatched") == []
    assert read.pop("weapon_skill_list") is None
    assert read.pop("weapon_info") is None
    assert read.pop("ability_list") is None
    assert read.pop("mech_property_list") is None
    assert read.pop("mech_property_slot") is None
    assert read.pop("terrain_adaptability") is None
    assert read.pop("faction_label") is None
    assert read.pop("combination_info") is None
    assert read.pop("unit_names") is None
    expected = json.loads(json.dumps(case.unit_detail))
    if read["pilot_condition"] is not None:
        assert read["pilot_condition"].pop("state") is None
        assert read["pilot_condition"].pop("damage") is None
        expected["pilot_condition"].pop("state", None)
        expected["pilot_condition"].pop("damage", None)
    assert read == expected


def test_reads_only_the_given_blocks() -> None:
    tab = next(case for case in RULED if case.screen == "unit_detail_state")

    reading = OpenCvUnitDetailParser().parse(_frame(tab), frozenset({ReadingBlock.TOTAL_POWER}))

    assert reading.total_power is not None
    assert (reading.mech_parameters, reading.pilot_parameters) == (None, None)


def test_a_glyph_that_matches_no_template_gives_the_field_as_unmatched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tab = next(case for case in RULED if case.screen == "unit_detail_state")
    real = glyphs.templates
    percent = {"percent": real("damage")["percent"]}
    monkeypatch.setattr(
        glyphs, "templates", lambda font: percent if font == "power" else real(font)
    )
    blocks = frozenset({ReadingBlock.TOTAL_POWER, ReadingBlock.MECH_PARAMETERS})

    reading = OpenCvUnitDetailParser().parse(_frame(tab), blocks)

    assert reading.unmatched == ("total_power",)
    assert reading.total_power is None
    assert reading.mech_parameters is not None


def test_a_block_that_the_frame_does_not_show_raises() -> None:
    summary = next(case for case in RULED if case.screen == "unit_detail_summary")
    blocks = frozenset({ReadingBlock.MECH_CONDITION, ReadingBlock.MECH_PARAMETERS})

    with pytest.raises(BlocksNotShown) as raised:
        OpenCvUnitDetailParser().parse(_frame(summary), blocks)

    assert raised.value.blocks == {ReadingBlock.MECH_PARAMETERS}


def test_the_frames_of_other_pages_show_no_block() -> None:
    others = [
        case for case in cases() if not case.screen.startswith(("unit_detail", "weapon_info"))
    ]

    for case in others:
        # Both '裝置一覽' windows, in a stage and outside it, show the mech property list.
        blocks = frozenset(ReadingBlock) - (
            {ReadingBlock.MECH_PROPERTY_LIST}
            if case.screen.startswith("mech_property_list")
            else set()
        )
        with pytest.raises(BlocksNotShown) as raised:
            OpenCvUnitDetailParser().parse(_frame(case), blocks)
        assert raised.value.blocks == blocks, case.id


def test_card_level_ignores_white_portrait_highlight_at_left_edge() -> None:
    tab = next(
        case
        for case in RULED
        if case.unit_detail is not None
        and isinstance(mech := case.unit_detail.get("mech_parameters"), dict)
        and isinstance(mech.get("level"), int)
    )
    assert tab.unit_detail is not None
    mech = tab.unit_detail["mech_parameters"]
    assert isinstance(mech, dict)
    expected_level = mech["level"]
    image = load_image(tab).copy()
    shifts, _ = block_shifts(image, frozenset({ReadingBlock.MECH_PARAMETERS}))
    dx = shifts[ReadingBlock.MECH_PARAMETERS]
    left, top, _, bottom = MECH_LEVEL
    # Simulate a bright white mech armor highlight leaking into the left edge of MECH_LEVEL.
    image[top + 8 : bottom - 2, left + dx : left + dx + 17] = (255, 255, 255)

    reading = OpenCvUnitDetailParser().parse(
        Frame(image, captured_at=0.0, seq=0), frozenset({ReadingBlock.MECH_PARAMETERS})
    )

    assert reading.unmatched == ()
    assert reading.mech_parameters is not None
    assert reading.mech_parameters.level == expected_level


def _half_size_color(image: np.ndarray) -> np.ndarray:
    luma, red, blue = cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2YCrCb))
    height, width = luma.shape
    red, blue = (
        cv2.resize(
            cv2.resize(channel, (width // 2, height // 2), interpolation=cv2.INTER_AREA),
            (width, height),
            interpolation=cv2.INTER_LINEAR,
        )
        for channel in (red, blue)
    )
    return cv2.cvtColor(cv2.merge((luma, red, blue)), cv2.COLOR_YCrCb2BGR)


BLINKING = frozenset(ReadingBlock(block.value) for block in blinking_blocks())
BLINKING_CASES = [
    case
    for case in RULED
    if case.unit_detail is not None
    and all(case.unit_detail.get(block.value) is not None for block in BLINKING)
]


# A video stream keeps the color at half size. A blinking block is read by its contrast to
# the background, so the color size does not change the reading.
@pytest.mark.parametrize("case", BLINKING_CASES, ids=[case.id for case in BLINKING_CASES])
def test_reads_the_blinking_blocks_the_same_with_the_color_at_half_size(case: Case) -> None:
    parser = OpenCvUnitDetailParser()
    lossless = _frame(case)
    stream = Frame(_half_size_color(lossless.image), captured_at=0.0, seq=case.index)

    assert parser.parse(stream, BLINKING) == parser.parse(lossless, BLINKING)
