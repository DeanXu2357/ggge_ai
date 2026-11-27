from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import numpy as np

import pytest

from ggge_ai_2.planner.weapon_skill_survey import list_shift
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.ability_list import (
    _chip,  # pyright: ignore[reportPrivateUsage]
    ability_cards,
)
from ggge_ai_2.unitdetailparser.contract import (
    AbilityList,
    AbilitySection,
    BlocksNotShown,
    ChipKind,
    ReadingBlock,
)
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.unitdetailparser.shown import block_shifts
from tests.ggge_ai_2.dataset import DraftedCase, drafted_cases, load_drafted_image

DRAFTED = [case for case in drafted_cases() if case.ability_list is not None]
# The card edges come from the shadow under each card, so a reading can differ by a few rows.
ROWS = 4
# The scroll of the device between ability_0 and each next frame, measured on the device.
SHIFTS = (295, 291, 300, 294, 291, 153)
SHIFT_ROWS = 3


def _read(case: DraftedCase) -> tuple[AbilityList, tuple[str, ...]]:
    frame = Frame(load_drafted_image(case), captured_at=0.0, seq=0)
    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.ABILITY_LIST}))
    assert reading.ability_list is not None
    return reading.ability_list, reading.unmatched


def _drafted(case: DraftedCase) -> dict[str, Any]:
    assert case.ability_list is not None
    return case.ability_list


def _near(read: int, drafted: int) -> bool:
    return abs(read - drafted) <= ROWS


def _case(name: str) -> DraftedCase:
    return next(case for case in drafted_cases() if case.id.endswith(name))


@pytest.mark.parametrize("case", DRAFTED, ids=[case.id for case in DRAFTED])
def test_reads_the_whole_headers_and_the_none_sections(case: DraftedCase) -> None:
    listing, _ = _read(case)

    drafted = _drafted(case)
    assert [header.section.value for header in listing.headers] == [
        h["section"] for h in drafted["headers"]
    ]
    assert all(
        _near(header.top, h["top"])
        for header, h in zip(listing.headers, drafted["headers"], strict=True)
    )
    assert [section.value for section in listing.none] == drafted["none"]


def _rows(read: Sequence[Any], drafted: list[dict[str, Any]]) -> bool:
    return len(read) == len(drafted) and all(
        _near(element.top, d["top"]) and _near(element.bottom, d["bottom"])
        for element, d in zip(read, drafted, strict=True)
    )


@pytest.mark.parametrize("case", DRAFTED, ids=[case.id for case in DRAFTED])
def test_reads_the_whole_titles_panels_and_icons(case: DraftedCase) -> None:
    listing, unmatched = _read(case)

    drafted = _drafted(case)
    assert [(t.level, t.group) for t in listing.titles] == [
        (t["level"], t["group"]) for t in drafted["titles"]
    ]
    assert [p.chip and p.chip.kind and p.chip.kind.value for p in listing.panels] == [
        p["chip"] for p in drafted["panels"]
    ]
    assert _rows(listing.titles, drafted["titles"])
    assert _rows(listing.panels, drafted["panels"])
    assert _rows(listing.icons, drafted["icons"])
    assert unmatched == ()


@pytest.mark.parametrize("case", DRAFTED, ids=[case.id for case in DRAFTED])
def test_cuts_the_name_the_icon_and_the_lines(case: DraftedCase) -> None:
    listing, _ = _read(case)

    for title in listing.titles:
        assert title.name.image.shape[0] >= 30 and title.name.image.shape[1] >= 80
    for icon in listing.icons:
        assert icon.image.shape[:2] == pytest.approx((125, 125), abs=5)
    for panel in listing.panels:
        assert panel.lines.image.shape[0] >= 40
        assert panel.lines.image.shape[1] >= 1000


def _views() -> list[np.ndarray]:
    return [_read(_case(f"ability_{index}"))[0].view for index in range(len(SHIFTS) + 1)]


def _merged(elements: list[tuple[int, Any]]) -> list[Any]:
    """Keep one element of each list top. The planner step writes the real merge."""
    kept: list[tuple[int, Any]] = []
    for top, element in sorted(elements, key=lambda item: item[0]):
        if not kept or top - kept[-1][0] > SHIFT_ROWS:
            kept.append((top, element))
    return [element for _, element in kept]


def _shifted(element: Any, offset: int) -> Any:
    if hasattr(element, "bottom"):
        return replace(element, top=element.top + offset, bottom=element.bottom + offset)
    return replace(element, top=element.top + offset)


def test_the_elements_of_all_frames_give_the_whole_list() -> None:
    views = _views()
    offsets = [0]
    for previous, current in zip(views, views[1:]):
        shift = list_shift(previous, current)
        assert shift is not None
        offsets.append(offsets[-1] + shift)
    listings = [_read(_case(f"ability_{index}"))[0] for index in range(len(views))]

    def gather(kind: str) -> list[Any]:
        return _merged(
            [
                (element.top + offset, _shifted(element, offset))
                for listing, offset in zip(listings, offsets, strict=True)
                for element in getattr(listing, kind)
            ]
        )

    cards = ability_cards(
        gather("headers"), [], gather("titles"), gather("panels"), gather("icons")
    )

    def summary(section: AbilitySection) -> list[tuple[int | None, bool, list[str | None]]]:
        return [
            (
                card.level,
                card.group,
                [e.chip and e.chip.kind and e.chip.kind.value for e in card.entries],
            )
            for card in cards[section]
        ]

    assert set(cards) == set(AbilitySection)
    assert summary(AbilitySection.MECH_ABILITIES) == [
        (3, False, [None]),
        (3, False, [None]),
        (2, False, [None]),
    ]
    assert summary(AbilitySection.PILOT_ABILITIES) == [
        (4, False, [None]),
        (5, False, ["series"]),
        (None, True, [None, "tag", "tag"]),
        (1, False, [None]),
    ]
    assert summary(AbilitySection.OPTIONAL_PARTS) == [(None, False, [None])]
    assert [card.icon is not None for found in cards.values() for card in found] == [True] * 8


@pytest.mark.parametrize(
    ("name", "panel_top", "kind"),
    [
        ("ability_3", 230, ChipKind.SERIES),
        ("ability_4", 287, ChipKind.TAG),
        ("ability_4", 526, ChipKind.TAG),
        ("ability_3", 497, None),
    ],
)
def test_reads_the_chip_kind_of_a_panel(name: str, panel_top: int, kind: ChipKind | None) -> None:
    image = load_drafted_image(_case(name))
    dx = block_shifts(image, frozenset({ReadingBlock.ABILITY_LIST}))[0][ReadingBlock.ABILITY_LIST]
    unmatched: list[str] = []

    chip = _chip(image, panel_top, dx, unmatched)

    assert (chip and chip.kind) == kind
    assert unmatched == []


def test_the_view_of_two_neighbor_frames_gives_the_scroll_between_them() -> None:
    views = _views()

    shifts = [list_shift(previous, current) for previous, current in zip(views, views[1:])]

    assert all(
        shift is not None and abs(shift - measured) <= SHIFT_ROWS
        for shift, measured in zip(shifts, SHIFTS, strict=True)
    ), shifts


def test_a_frame_without_the_list_raises_blocks_not_shown() -> None:
    frame = Frame(load_drafted_image(_case("device_open")), captured_at=0.0, seq=0)

    with pytest.raises(BlocksNotShown) as raised:
        OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.ABILITY_LIST}))

    assert raised.value.blocks == frozenset({ReadingBlock.ABILITY_LIST})
