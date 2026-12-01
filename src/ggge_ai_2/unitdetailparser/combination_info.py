from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    CombinationHeader,
    CombinationInfo,
    CombinationSection,
)
from ggge_ai_2.unitdetailparser.glyphs import similarity, templates
from ggge_ai_2.unitdetailparser.weapon_list import (
    BLUE_LEAD,
    HEADER_BAR_X,
    HEADER_BOX,
    LIST_BOTTOM,
    LIST_TOP,
    VIEW_COLUMNS,
    runs,
)

# The bar of '修正效果' has no icon next to it and is shorter than the other bars: 22 to 25
# rows on the draft frames.
BAR_ROWS = 20
BAR_BLUE = 150
SEARCH = 4
# The mech header and the pilot header of one word differ only in the icon, and one scores
# up to 0.81 on the template of the other. The right template scores at least 0.97.
HEADER_SCORE = 0.9


def read_combination_info(image: np.ndarray, dx: int = 0) -> CombinationInfo:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    view = gray[LIST_TOP:LIST_BOTTOM, VIEW_COLUMNS[0] + dx : VIEW_COLUMNS[1] + dx]
    return CombinationInfo(_headers(image, gray, dx), np.ascontiguousarray(view))


def _headers(image: np.ndarray, gray: np.ndarray, dx: int) -> tuple[CombinationHeader, ...]:
    x = HEADER_BAR_X + dx
    column = image[LIST_TOP:LIST_BOTTOM, x].astype(np.int32)
    bar = (column[:, 0] - column[:, 2] > BLUE_LEAD) & (column[:, 0] > BAR_BLUE)
    left, up, right, down = HEADER_BOX
    found: list[CombinationHeader] = []
    for top, _ in runs(bar, BAR_ROWS):
        if top + down > LIST_BOTTOM:
            continue
        patch = gray[
            top + up - SEARCH : top + down + SEARCH,
            x + left - SEARCH : x + right + SEARCH,
        ]
        section, score = max(
            (
                (CombinationSection(name), similarity(patch, template))
                for name, template in templates("combinationheader").items()
            ),
            key=lambda item: item[1],
        )
        if score >= HEADER_SCORE:
            found.append(CombinationHeader(section, top))
    return tuple(found)
