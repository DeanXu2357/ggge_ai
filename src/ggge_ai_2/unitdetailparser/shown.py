from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.glyphs import Box, crop, similarity, templates

# The fixed label text of each block.
LABELS: dict[ReadingBlock, Box] = {
    ReadingBlock.TOTAL_POWER: (315, 150, 505, 202),
    ReadingBlock.MECH_PARAMETERS: (486, 248, 600, 530),
    ReadingBlock.PILOT_PARAMETERS: (486, 595, 600, 880),
    ReadingBlock.MECH_CONDITION: (355, 615, 440, 655),
    ReadingBlock.PILOT_CONDITION: (1395, 615, 1480, 655),
}
LABEL_MARGIN = 8
# The ruled frames score at least 0.99. The frames of the other ruled pages score at most
# 0.61 at these places.
LABEL_SCORE = 0.8


def label_area(gray: np.ndarray, block: ReadingBlock) -> np.ndarray:
    left, top, right, bottom = LABELS[block]
    return crop(
        gray, (left - LABEL_MARGIN, top - LABEL_MARGIN, right + LABEL_MARGIN, bottom + LABEL_MARGIN)
    )


def not_shown(image: np.ndarray, blocks: frozenset[ReadingBlock]) -> frozenset[ReadingBlock]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return frozenset(
        block
        for block in blocks
        if similarity(label_area(gray, block), templates("label")[block.value]) < LABEL_SCORE
    )
