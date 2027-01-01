from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import cv2
import numpy as np

import pytest

from ggge_ai_2.planner.list_scroll import list_shift
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.unitdetailparser.ability_list import (
    _chips,  # pyright: ignore[reportPrivateUsage]
    read_ability_list,
)
from ggge_ai_2.unitdetailparser.contract import (
    AbilityHeader,
    AbilityList,
    AbilitySection,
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
    assert [[c.kind and c.kind.value for c in p.chips] for p in listing.panels] == [
        [p["chip"]["kind"]] if p["chip"] else [] for p in labeled["panels"]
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

    chips = _chips(image, panel_top, dx, unmatched)

    assert [chip.kind for chip in chips] == ([] if kind is None else [kind])
    assert unmatched == []


# A crop of an emulator frame, run 20261224-041940, frame 398381. The first line of the panel
# of the ability shows 'TAG 主角 & SERIES 機動戰士Gundam GQuuuuuuX'.
TWO_CHIPS = Path(__file__).resolve().parents[3] / "fixtures/decoded/ability_two_chips_x780_y230.png"
TWO_CHIPS_DX = 2


def test_a_line_with_two_chips_does_not_split_its_panel() -> None:
    crop = cv2.imread(str(TWO_CHIPS))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[230 : 230 + crop.shape[0], 780 : 780 + crop.shape[1]] = crop
    unmatched: list[str] = []

    panels = read_ability_list(image, unmatched, TWO_CHIPS_DX).panels

    assert [[chip.kind for chip in panel.chips] for panel in panels[-2:]] == [
        [ChipKind.TAG, ChipKind.SERIES],
        [],
    ]
    panel = panels[-2]
    assert _near(panel.top, 454) and _near(panel.bottom, 627)
    # The '&' starts at column 1152 of the frame. It is in no crop.
    first, second = (chip.image.image for chip in panel.chips)
    assert 937 + first.shape[1] < 1152 < 2005 - second.shape[1]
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


DECODED = Path(__file__).resolve().parents[3] / "fixtures/decoded"


def _decoded_list(frame_seq: int) -> np.ndarray:
    crop = cv2.imread(str(DECODED / f"ability_list_{frame_seq}_x770_y210.png"))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[210 : 210 + crop.shape[0], 770 : 770 + crop.shape[1]] = crop
    return image


# Frames that the device service stream gave in run 20261217-220203 of #130. On the phone,
# each header shows over a whole bar, and the card above it has one description.
@pytest.mark.parametrize(
    ("frame_seq", "headers"),
    [
        (
            18216,
            [
                AbilityHeader(AbilitySection.PILOT_ABILITIES, 531),
                AbilityHeader(AbilitySection.OPTIONAL_PARTS, 751),
            ],
        ),
        (14357, [AbilityHeader(AbilitySection.OPTIONAL_PARTS, 751)]),
    ],
)
def test_reads_each_header_of_a_decoded_frame_and_no_panel_on_its_bar(
    frame_seq: int, headers: list[AbilityHeader]
) -> None:
    listing = read_ability_list(_decoded_list(frame_seq), [])

    assert [header.section for header in listing.headers] == [h.section for h in headers]
    assert all(
        abs(found.top - header.top) <= ROWS
        for found, header in zip(listing.headers, headers, strict=True)
    )
    on_a_bar = [
        panel
        for panel in listing.panels
        for header in headers
        if header.top - ROWS <= panel.top <= header.top + 30
    ]
    assert on_a_bar == []


# Frames that the device service stream gave in run 20261218-004550 of #130. The rule under
# each title spreads over 3 rows. Each rule is 11 or 12 rows above the first panel of its card.
@pytest.mark.parametrize(
    ("frame_seq", "rules"),
    [(123157, [306, 658]), (123256, [373, 640])],
)
def test_reads_each_title_whose_rule_spreads_over_rows(frame_seq: int, rules: list[int]) -> None:
    listing = read_ability_list(_decoded_list(frame_seq), [])

    assert len(listing.titles) == len(rules)
    assert all(
        abs(title.bottom - rule) <= ROWS for title, rule in zip(listing.titles, rules, strict=True)
    )


# Run 20261218-022318: the list top cuts a card and shows only the last 9 rows of its title.
def test_reads_no_title_that_the_list_top_cuts() -> None:
    listing = read_ability_list(_decoded_list(219258), [])

    assert [title.top for title in listing.titles] == [387]


# Two frames that the device service stream gave of one still screen, after run 20270101-020748.
# The name '契合度：機動戰士Gundam GQuuuuuuX' covers more than half of the title columns.
@pytest.mark.parametrize("frame_seq", [3852136, 3852146])
def test_reads_a_title_whose_name_covers_most_of_its_line(frame_seq: int) -> None:
    unmatched: list[str] = []

    titles = read_ability_list(_decoded_list(frame_seq), unmatched).titles

    assert [title.level for title in titles] == [3, 2]
    assert all(
        _near(title.top, top) and _near(title.bottom, rule)
        for title, (top, rule) in zip(titles, [(373, 430), (535, 592)], strict=True)
    )
    assert unmatched == []


# Run 20261224-194840: the list top leaves only 6 rows of the gap above the first card.
def test_reads_a_title_close_to_the_list_top() -> None:
    listing = read_ability_list(_decoded_list(1969540), [])

    assert _near(listing.titles[0].top, 228)
    assert listing.titles[0].top < listing.panels[0].top


# Frame 3852146 has a single-row background match at row 508 above the first card's bottom margin
# at row 510. Moving the second title's dark stroke rows (583-584) to rows 565-566 places them
# inside 'RULE_PLACE' of row 510.
def test_does_not_read_a_card_bottom_as_a_title_when_the_next_title_has_dark_strokes() -> None:
    image = _decoded_list(3852146)
    image[565:567, 935:2003] = image[583:585, 935:2003]
    unmatched: list[str] = []

    titles = read_ability_list(image, unmatched).titles

    assert [(title.top, title.bottom) for title in titles] == [(373, 430), (535, 592)]
    assert unmatched == []
