from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

import pytest

from ggge_ai_2.planner.weapon_skill_survey import list_shift
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.ability_list import (
    _chip,  # pyright: ignore[reportPrivateUsage]
)
from ggge_ai_2.unitdetailparser.contract import (
    AbilityList,
    BlocksNotShown,
    ChipKind,
    ReadingBlock,
)
from ggge_ai_2.unitdetailparser.opencv_parser import OpenCvUnitDetailParser
from ggge_ai_2.unitdetailparser.shown import block_shifts
from tests.ggge_ai_2.dataset import Case, cases, load_image

DRAFTED = [case for case in cases() if case.ability_list is not None]
# The card edges come from the shadow under each card, so a reading can differ by a few rows.
ROWS = 4
# The scroll of the device between ability_0 and each next frame, measured on the device.
SHIFTS = (295, 291, 300, 294, 291, 153)
SHIFT_ROWS = 3


def _read(case: Case) -> tuple[AbilityList, tuple[str, ...]]:
    frame = Frame(load_image(case), captured_at=0.0, seq=0)
    reading = OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.ABILITY_LIST}))
    assert reading.ability_list is not None
    return reading.ability_list, reading.unmatched


def _labeled(case: Case) -> dict[str, Any]:
    assert case.ability_list is not None
    return case.ability_list


def _near(read: int, labeled: int) -> bool:
    return abs(read - labeled) <= ROWS


def _case(name: str) -> Case:
    return next(case for case in cases() if case.id.endswith(name))


@pytest.mark.parametrize("case", DRAFTED, ids=[case.id for case in DRAFTED])
def test_reads_the_whole_headers_and_the_none_sections(case: Case) -> None:
    listing, _ = _read(case)

    labeled = _labeled(case)
    assert [header.section.value for header in listing.headers] == [
        h["section"] for h in labeled["headers"]
    ]
    assert all(
        _near(header.top, h["top"])
        for header, h in zip(listing.headers, labeled["headers"], strict=True)
    )
    assert [section.value for section in listing.none] == labeled["none"]


def _rows(read: Sequence[Any], labeled: list[dict[str, Any]]) -> bool:
    return len(read) == len(labeled) and all(
        _near(element.top, d["top"]) and _near(element.bottom, d["bottom"])
        for element, d in zip(read, labeled, strict=True)
    )


@pytest.mark.parametrize("case", DRAFTED, ids=[case.id for case in DRAFTED])
def test_reads_the_whole_titles_panels_and_icons(case: Case) -> None:
    listing, unmatched = _read(case)

    labeled = _labeled(case)
    assert [(t.level, t.group) for t in listing.titles] == [
        (t["level"], t["group"]) for t in labeled["titles"]
    ]
    assert [p.chip and p.chip.kind and p.chip.kind.value for p in listing.panels] == [
        p["chip"] and p["chip"]["kind"] for p in labeled["panels"]
    ]
    assert _rows(listing.titles, labeled["titles"])
    assert _rows(listing.panels, labeled["panels"])
    assert _rows(listing.icons, labeled["icons"])
    assert unmatched == ()


@pytest.mark.parametrize("case", DRAFTED, ids=[case.id for case in DRAFTED])
def test_cuts_the_name_the_icon_and_the_lines(case: Case) -> None:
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
    image = load_image(_case(name))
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
    frame = Frame(load_image(_case("device_open")), captured_at=0.0, seq=0)

    with pytest.raises(BlocksNotShown) as raised:
        OpenCvUnitDetailParser().parse(frame, frozenset({ReadingBlock.ABILITY_LIST}))

    assert raised.value.blocks == frozenset({ReadingBlock.ABILITY_LIST})


# The labeled tops of one element in two frames can differ by a few rows from the measured scroll.
SAME_ELEMENT_ROWS = 6


def test_each_labeled_element_holds_its_text_and_the_same_text_in_each_frame() -> None:
    offsets = [0]
    for shift in SHIFTS:
        offsets.append(offsets[-1] + shift)
    seen: dict[str, list[tuple[int, Any]]] = {"titles": [], "panels": []}

    for index, offset in enumerate(offsets):
        labeled = _labeled(_case(f"ability_{index}"))
        for title in labeled["titles"]:
            assert title["name"]
            seen["titles"].append((title["top"] + offset, title["name"]))
        for panel in labeled["panels"]:
            assert panel["lines"]
            chip = panel["chip"]
            assert chip is None or (chip["label"] and chip["text"] and chip["kind"])
            seen["panels"].append((panel["top"] + offset, (panel["lines"], chip)))

    for elements in seen.values():
        for top, content in elements:
            assert all(
                other == content
                for other_top, other in elements
                if abs(other_top - top) <= SAME_ELEMENT_ROWS
            )
