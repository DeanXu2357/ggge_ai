from __future__ import annotations

from typing import Any

import pytest

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.contract import ReadingBlock, WeaponSkillList
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from tests.ggge_ai_2.dataset import DraftedCase, drafted_cases, load_drafted_image

RULED = [case for case in drafted_cases() if case.weapon_skill_list is not None]
# The card edges come from the shadow under each card, so a reading can differ by a few rows.
ROWS = 4


def _read(case: DraftedCase) -> tuple[WeaponSkillList, tuple[str, ...]]:
    frame = Frame(load_drafted_image(case), captured_at=0.0, seq=0)
    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.WEAPON_SKILL_LIST}))
    assert reading.weapon_skill_list is not None
    return reading.weapon_skill_list, reading.unmatched


def _ruling(case: DraftedCase) -> dict[str, Any]:
    assert case.weapon_skill_list is not None
    return case.weapon_skill_list


def _near(read: int, ruled: int) -> bool:
    return abs(read - ruled) <= ROWS


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_whole_headers(case: DraftedCase) -> None:
    listing, _ = _read(case)

    ruled = _ruling(case)["headers"]
    assert [header.section.value for header in listing.headers] == [h["section"] for h in ruled]
    assert all(
        _near(header.top, h["top"]) for header, h in zip(listing.headers, ruled, strict=True)
    )


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_numbers_of_the_whole_weapon_cards(case: DraftedCase) -> None:
    listing, unmatched = _read(case)

    ruled = _ruling(case)["weapons"]
    assert [(card.range, card.power, card.en) for card in listing.weapons] == [
        (w["range"], w["power"], w["en"]) for w in ruled
    ]
    assert all(
        _near(card.top, w["top"]) and _near(card.bottom, w["bottom"])
        for card, w in zip(listing.weapons, ruled, strict=True)
    )
    assert unmatched == ()


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_level_and_sp_of_the_whole_skill_cards(case: DraftedCase) -> None:
    listing, unmatched = _read(case)

    ruled = _ruling(case)["skills"]
    assert [(card.level, card.sp) for card in listing.skills] == [
        (s["level"], s["sp"]) for s in ruled
    ]
    assert all(
        _near(card.top, s["top"]) and _near(card.bottom, s["bottom"])
        for card, s in zip(listing.skills, ruled, strict=True)
    )
    assert unmatched == ()


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_cuts_the_name_and_the_description_of_each_skill_card(case: DraftedCase) -> None:
    listing, _ = _read(case)

    for card in listing.skills:
        assert card.name.image.shape[0] >= 20 and card.name.image.shape[1] >= 40
        assert card.description.image.shape[0] >= 40
        assert card.description.image.shape[1] >= 600


def test_the_view_of_two_frames_gives_the_scroll_between_them() -> None:
    first, _ = _read(next(case for case in RULED if case.id.endswith("scroll3")))
    second, _ = _read(next(case for case in RULED if case.id.endswith("scroll4")))

    assert first.view.shape == second.view.shape
    assert first.view.ndim == 2
