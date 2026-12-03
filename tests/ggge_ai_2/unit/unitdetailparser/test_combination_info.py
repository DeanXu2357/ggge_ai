from __future__ import annotations

import numpy as np

from ggge_ai_2.unitdetailparser.combination_info import (
    PANEL,
    SERIES_LEFT,
    SERIES_PITCH,
    read_combination_info,
)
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
