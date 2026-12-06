from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.glyphs import Box, crop, templates

# The fixed label text of each block.
LABELS: dict[ReadingBlock, Box] = {
    ReadingBlock.TOTAL_POWER: (315, 150, 505, 202),
    ReadingBlock.MECH_PARAMETERS: (486, 248, 600, 530),
    ReadingBlock.PILOT_PARAMETERS: (486, 595, 600, 880),
    ReadingBlock.MECH_CONDITION: (355, 615, 440, 655),
    ReadingBlock.PILOT_CONDITION: (1395, 615, 1480, 655),
    # The title '武裝詳情', in pixels of the labeled frame v2tab20261126-info-w1.
    ReadingBlock.WEAPON_INFO: (1078, 70, 1250, 116),
    # The title '裝置一覽', in pixels of the labeled frame v2ab20261127_device_open.
    ReadingBlock.MECH_PROPERTY_LIST: (1075, 64, 1250, 118),
}
# The list has no label of its own. The left column shows on every tab, so its label gives
# the shift of the list too.
LABEL_OF = {
    ReadingBlock.WEAPON_SKILL_LIST: ReadingBlock.MECH_PARAMETERS,
    ReadingBlock.ABILITY_LIST: ReadingBlock.MECH_PARAMETERS,
    ReadingBlock.COMBINATION_INFO: ReadingBlock.MECH_PARAMETERS,
    ReadingBlock.MECH_PROPERTY_SLOT: ReadingBlock.MECH_CONDITION,
    ReadingBlock.TERRAIN_ADAPTABILITY: ReadingBlock.MECH_CONDITION,
    ReadingBlock.FACTION_LABEL: ReadingBlock.MECH_CONDITION,
    ReadingBlock.UNIT_NAMES: ReadingBlock.MECH_CONDITION,
}
# Display cutout insets shift centered modals horizontally between landscape orientations.
LABEL_SHIFT = 48
LABEL_MARGIN = 8
# The ruled frames score at least 0.99. The frames of the other ruled pages score at most
# 0.61 at these places.
LABEL_SCORE = 0.8


def _locate_label(gray: np.ndarray, block: ReadingBlock) -> tuple[float, int]:
    block = LABEL_OF.get(block, block)
    left, top, right, bottom = LABELS[block]
    search_left = max(0, left - LABEL_SHIFT)
    search_top = max(0, top - LABEL_MARGIN)
    area = crop(
        gray,
        (
            search_left,
            search_top,
            min(gray.shape[1], right + LABEL_SHIFT),
            min(gray.shape[0], bottom + LABEL_MARGIN),
        ),
    )
    _, score, _, (offset_x, _) = cv2.minMaxLoc(
        cv2.matchTemplate(area, templates("label")[block.value], cv2.TM_CCOEFF_NORMED)
    )
    return float(score), search_left + offset_x - left


def block_shifts(
    image: np.ndarray, blocks: frozenset[ReadingBlock]
) -> tuple[dict[ReadingBlock, int], frozenset[ReadingBlock]]:
    """Return the horizontal shift of each shown block and the set of blocks not shown."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    shifts: dict[ReadingBlock, int] = {}
    missing: list[ReadingBlock] = []
    for block in blocks:
        score, dx = _locate_label(gray, block)
        if score < LABEL_SCORE:
            missing.append(block)
        else:
            shifts[block] = dx
    return shifts, frozenset(missing)


def not_shown(image: np.ndarray, blocks: frozenset[ReadingBlock]) -> frozenset[ReadingBlock]:
    return block_shifts(image, blocks)[1]
