from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.combination_info import (
    ARROW,
    ARROW_ROWS,
    NONE_COLUMNS,
    PANEL,
    SERIES_LEFT,
    SERIES_PITCH,
    TAG_LEFT,
    TAG_PATCH,
    TAG_PITCH,
    TAG_PLAIN,
    _low_confidence,
    read_combination_info,
)
from ggge_ai_2.unitdetailparser.contract import (
    CombinationHeader,
    CombinationSection,
    CombinationTag,
    TextImage,
)
from ggge_ai_2.unitdetailparser.glyphs import templates
from ggge_ai_2.unitdetailparser.weapon_list import LIST_BOTTOM


def _frame() -> np.ndarray:
    return np.full((1080, 2340, 3), PANEL, dtype=np.uint8)


def _draw_series_card(
    image: np.ndarray, top: int, column: int, *, panel_band: tuple[int, int] | None = None
) -> None:
    left = SERIES_LEFT + SERIES_PITCH * column
    right = left + 260
    bottom = min(LIST_BOTTOM, top + 158)
    image[top:bottom, left:right] = (40, 40, 40)
    if panel_band is not None:
        # Simulate light-gray artwork near the inner edges matching the list background,
        # while the center artwork still connects the top and bottom halves in 2D.
        band_top, band_bottom = panel_band
        image[top + band_top : top + band_bottom, left : left + 12] = PANEL
        image[top + band_top : top + band_bottom, right - 12 : right] = PANEL


def test_series_card_with_background_colored_edge_band_is_still_detected() -> None:
    image = _frame()
    _draw_series_card(image, top=339, column=0, panel_band=(80, 95))
    _draw_series_card(image, top=339, column=1)

    info = read_combination_info(image)

    assert [(item.top, item.column) for item in info.series] == [(339, 0), (339, 1)]
    assert all(item.logo.image.shape == (158, 260, 3) for item in info.series)


def test_series_card_cut_by_the_list_bottom_is_skipped() -> None:
    image = _frame()
    _draw_series_card(image, top=533, column=0)
    _draw_series_card(image, top=755, column=0)

    info = read_combination_info(image)

    assert [(item.top, item.column) for item in info.series] == [(533, 0)]


def _draw_none(image: np.ndarray, top: int) -> None:
    none_template = templates("none")["無"]
    h, w = none_template.shape
    left = (NONE_COLUMNS[0] + NONE_COLUMNS[1] - w) // 2
    ink = none_template > 0
    patch = image[top : top + h, left : left + w]
    patch[ink] = (80, 80, 80)


def _draw_tag_pill(image: np.ndarray, top: int, left: int, *, bonus: bool = False) -> None:
    pill_color = (70, 200, 60) if bonus else TAG_PLAIN
    image[top : top + 41, left : left + 408] = (140, 135, 130)
    image[top + 2 : top + 39, left + 95 : left + 406] = pill_color
    chip = templates("chip")["tag"]
    ch, cw = chip.shape
    patch_left = left + TAG_PATCH[0] + (TAG_PATCH[1] - TAG_PATCH[0] - cw) // 2
    patch_top = top + (41 - ch) // 2
    image[patch_top : patch_top + ch, patch_left : patch_left + cw] = np.repeat(
        chip[..., None], 3, axis=2
    )
    if bonus:
        # Draw a narrow green up-arrow bridging upward toward the tag above.
        image[
            top + ARROW_ROWS[0] : top,
            left + ARROW[0] + 6 : left + ARROW[1] - 6,
        ] = (50, 210, 50)


def test_tags_adapt_to_horizontal_shift_and_separate_stacked_bonus_arrow() -> None:
    image = _frame()
    shift = 12
    _draw_tag_pill(image, top=440, left=TAG_LEFT + shift, bonus=False)
    # Stacked 13 px below so the 14 px green up-arrow touches the bottom of the upper tag.
    _draw_tag_pill(image, top=493, left=TAG_LEFT + shift, bonus=True)
    _draw_tag_pill(image, top=440, left=TAG_LEFT + TAG_PITCH + shift, bonus=False)

    info = read_combination_info(image)

    assert [(tag.column, tag.applied_bonus) for tag in info.tags] == [
        (0, False),
        (1, False),
        (0, True),
    ]
    assert [tag.top for tag in info.tags] == [440, 440, 493]


def test_low_confidence_accepts_explicit_none_and_flags_blank_or_conflict() -> None:
    headers = (
        CombinationHeader(CombinationSection.PILOT_TAGS, 500),
        CombinationHeader(CombinationSection.MECH_SERIES, 640),
    )
    tag = CombinationTag(540, 0, TextImage(np.zeros((10, 10, 3), np.uint8)), False)

    # Blank section with neither items nor '無' -> low confidence.
    blank = _frame()
    assert _low_confidence(blank, headers, (), (), 0) is True

    # Explicit '無' with no items -> confident empty section.
    with_none = _frame()
    _draw_none(with_none, top=560)
    assert _low_confidence(with_none, headers, (), (), 0) is False

    # Both '無' and an item in the same section -> low confidence.
    assert _low_confidence(with_none, headers, (tag,), (), 0) is True

    # Items with no '無' -> confident.
    assert _low_confidence(blank, headers, (tag,), (), 0) is False

    # Section with no following header in the frame (possibly cut by viewport bottom) -> not flagged.
    assert _low_confidence(blank, headers[:1], (), (), 0) is False


LOSSLESS = Path(__file__).resolve().parents[3] / "fixtures/lossless"


# A frame of the adb round 20261207-112830. The luminance of the series bar blends with the
# background on the edge rows, so the bar rows start above the bar.
def test_reads_a_header_whose_bar_edge_blends_with_the_background() -> None:
    crop = cv2.imread(str(LOSSLESS / "combination_info_2277_x770_y210.png"))
    assert crop is not None
    image = np.full((1080, 2340, 3), (215, 200, 194), np.uint8)
    image[210 : 210 + crop.shape[0], 770 : 770 + crop.shape[1]] = crop

    info = read_combination_info(image)

    assert [header.section for header in info.headers] == [
        CombinationSection.MECH_SERIES,
        CombinationSection.PILOT_SERIES,
        CombinationSection.MECH_PROPERTIES,
    ]
