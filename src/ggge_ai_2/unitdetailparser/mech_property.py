from __future__ import annotations

import numpy as np

from ggge_ai_2.unitdetailparser.contract import MechPropertyList, MechPropertyRow, TextImage
from ggge_ai_2.unitdetailparser.weapon_list import (
    CARD,
    CARD_TOLERANCE,
    PANEL,
    PANEL_TOLERANCE,
    runs,
    share,
)

# The places are in pixels of the drafted frame v2ab20261127_device_open; 'dx' moves them
# sideways.
# The list area of '裝置一覽' is between the two rules under the title and above '關閉'.
LIST_TOP, LIST_BOTTOM = 142, 907
# A strip at the right end of a row, right of the description panel, shows only the row
# color.
ROW_STRIP = (1614, 1622)
ROW_SHARE = 0.9
ROW_ROWS = 60
# A row that ends this near the list bottom has no shadow under it in the frame.
CUT_ROWS = 4
ICON_COLUMNS = (705, 852)
ICON_SHARE = 0.3
PANEL_BAND = (870, 1600)
PANEL_SHARE = 0.3
PANEL_ROWS = 20
TEXT = (856, 1612)
# The name line: from the top of the row to the rule above the panel.
NAME_ROWS = (5, -8)


def read_mech_property_list(image: np.ndarray, dx: int = 0) -> MechPropertyList:
    pixels = image.astype(np.int32)
    strip = pixels[LIST_TOP:LIST_BOTTOM, ROW_STRIP[0] + dx : ROW_STRIP[1] + dx]
    found = runs(share(strip, CARD, CARD_TOLERANCE) > ROW_SHARE, 1, LIST_TOP)
    rows: list[MechPropertyRow] = []
    cut = False
    for top, bottom in found:
        if bottom >= LIST_BOTTOM - CUT_ROWS:
            cut = True
        elif top > LIST_TOP and bottom - top + 1 >= ROW_ROWS:
            rows.append(_row(image, pixels, top, bottom, dx))
    return MechPropertyList(tuple(rows), cut)


def _row(image: np.ndarray, pixels: np.ndarray, top: int, bottom: int, dx: int) -> MechPropertyRow:
    band = pixels[top:bottom, PANEL_BAND[0] + dx : PANEL_BAND[1] + dx]
    panels = runs(share(band, PANEL, PANEL_TOLERANCE) > PANEL_SHARE, PANEL_ROWS, top)
    panel_top, panel_bottom = (panels[0][0], panels[-1][1]) if panels else (bottom, bottom)
    left, right = TEXT[0] + dx, TEXT[1] + dx
    name = image[top + NAME_ROWS[0] : panel_top + NAME_ROWS[1], left:right]
    description = image[panel_top : panel_bottom + 1, left:right]
    return MechPropertyRow(
        top=top,
        bottom=bottom,
        icon=_icon(image, pixels, top, bottom, dx),
        name=TextImage(name.copy()),
        description=TextImage(description.copy()),
    )


def _icon(image: np.ndarray, pixels: np.ndarray, top: int, bottom: int, dx: int) -> np.ndarray:
    left, right = ICON_COLUMNS[0] + dx, ICON_COLUMNS[1] + dx
    ink = np.abs(pixels[top:bottom, left:right] - np.array(CARD)).sum(axis=2) > CARD_TOLERANCE
    rows = np.nonzero(ink.mean(axis=1) > ICON_SHARE)[0]
    columns = np.nonzero(ink.mean(axis=0) > ICON_SHARE)[0]
    if rows.size == 0 or columns.size == 0:
        return image[top:top, left:left].copy()
    return image[
        top + int(rows[0]) : top + int(rows[-1]) + 1,
        left + int(columns[0]) : left + int(columns[-1]) + 1,
    ].copy()


# The icon place of the '裝置' slot of the summary, in pixels of a frame without the cutout
# shift.
SLOT_ICON = (992, 663, 1045, 715)
SLOT_COLOR = (120, 110, 105)
SLOT_TOLERANCE = 30
# Hypothesis: an empty slot shows only its flat gray in the icon place. No frame of an empty
# slot was seen. A filled slot differs from the gray in about 0.65 of the icon place.
SLOT_SHARE = 0.3


def read_mech_property_slot(image: np.ndarray, dx: int = 0) -> bool:
    left, top, right, bottom = SLOT_ICON
    area = image[top:bottom, left + dx : right + dx].astype(np.int32)
    differs = np.abs(area - np.array(SLOT_COLOR)).sum(axis=2) > SLOT_TOLERANCE
    return bool(differs.mean() > SLOT_SHARE)
