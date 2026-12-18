from __future__ import annotations

from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.screenmodel.contract import Rect
from ggge_ai_2.unitdetailparser.ability_list import section_headers as ability_headers
from ggge_ai_2.unitdetailparser.contract import ReadingBlock
from ggge_ai_2.unitdetailparser.shown import block_shifts
from ggge_ai_2.unitdetailparser.weapon_list import (
    BORDER_ROWS,
    CARD_BRIGHT,
    CARD_COLUMNS,
    CARD_EDGE_SHARE,
    CARD_MIN_HEIGHT,
    CARD_MIN_WIDTH,
    HEADER_BAR_X,
    HEADER_BOX,
    LIST_BOTTOM,
    LIST_TOP,
    has_table,
    skill_icon,
)
from ggge_ai_2.unitdetailparser.weapon_list import section_headers as action_headers


class ListCard(StrEnum):
    WEAPON = "weapon"
    SKILL = "skill"
    ABILITY = "ability"


class ListKind(StrEnum):
    """The list of the action tab or of the ability tab."""

    ACTION = "action"
    ABILITY = "ability"


# The blue bar of a weapon card stands right of the white area of the card. A skill card and
# an ability card are white up to their right edge.
BAR_GAP = 2
BAR_WIDTH = 18
# The bar is blue minus red by 120 to 180. The list background is by 15 to 25.
BAR_BLUE = 60
BAR_SHARE = 0.8
# The rows near the card corners are left out: the corners are round.
BAR_INSET = 5


def list_cards(image: np.ndarray) -> tuple[tuple[ListCard, Rect], ...]:
    """Return the kind and the box of each whole card in the list of the action or ability tab.

    A weapon card has the blue bar and the table of its values, and a skill card has the round
    skill icon. The list of these two tabs has no other card, so a card with none of them is an
    ability card. The white area of a weapon card can end left of its bar, so the table also
    tells a weapon card.
    """
    dx = _shift(image)
    if dx is None:
        return ()
    found: list[tuple[ListCard, Rect]] = []
    for box in _whole_cards(image, dx):
        left, top, right, bottom = box
        if _has_bar(image, top, bottom, right) or has_table(image, top, bottom, dx):
            kind = ListCard.WEAPON
        elif skill_icon(image, top, bottom, dx) is not None:
            kind = ListCard.SKILL
        else:
            kind = ListCard.ABILITY
        found.append((kind, (left, top, right, bottom)))
    return tuple(found)


def list_headers(image: np.ndarray) -> tuple[tuple[ListKind, Rect], ...]:
    """Return the list and the box of each section header in the list area.

    The list top can cut a header and leave only its line. Both lists have such a line, so
    a header without its title tells no list.
    """
    dx = _shift(image)
    if dx is None:
        return ()
    tops = [
        (ListKind.ACTION, header.top)
        for header in action_headers(image, dx)
        if header.section is not None
    ] + [(ListKind.ABILITY, header.top) for header, _ in ability_headers(image, dx)]
    left, up, right, down = HEADER_BOX
    x = HEADER_BAR_X + dx
    return tuple((kind, (x + left, top + up, x + right, top + down)) for kind, top in tops)


def _shift(image: np.ndarray) -> int | None:
    shifts, _ = block_shifts(image, frozenset({ReadingBlock.WEAPON_SKILL_LIST}))
    return shifts.get(ReadingBlock.WEAPON_SKILL_LIST)


def _whole_cards(image: np.ndarray, dx: int) -> list[Rect]:
    """Return the box of each card that the list top and the list bottom do not cut.

    The card is the bright component of the list area.
    """
    left = max(0, CARD_COLUMNS[0] + dx)
    right = min(image.shape[1], CARD_COLUMNS[1] + dx)
    gray = cv2.cvtColor(image[LIST_TOP:LIST_BOTTOM, left:right], cv2.COLOR_BGR2GRAY)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(
        (gray >= CARD_BRIGHT).astype(np.uint8), connectivity=8
    )
    height = gray.shape[0]
    boxes: list[Rect] = []
    for label in range(1, count):
        x, y, width, rows = (int(value) for value in stats[label, :4])
        if width < CARD_MIN_WIDTH or y <= BORDER_ROWS or y + rows >= height - BORDER_ROWS:
            continue
        # A tap effect can leave a narrow bright tail past the card edge.
        edge_rows = np.nonzero(
            (labels[y : y + rows, x : x + width] == label).mean(axis=1) >= CARD_EDGE_SHARE
        )[0]
        if edge_rows.size and edge_rows[-1] - edge_rows[0] + 1 >= CARD_MIN_HEIGHT:
            top = LIST_TOP + y + int(edge_rows[0])
            bottom = LIST_TOP + y + int(edge_rows[-1])
            boxes.append((left + x, top, left + x + width - 1, bottom))
    return boxes


def _has_bar(image: np.ndarray, top: int, bottom: int, right: int) -> bool:
    strip = image[
        top + BAR_INSET : bottom - BAR_INSET,
        right + BAR_GAP : right + BAR_GAP + BAR_WIDTH,
    ].astype(np.int32)
    if strip.size == 0:
        return False
    blue = (strip[..., 0] - strip[..., 2] > BAR_BLUE).mean(axis=0)
    return bool((blue > BAR_SHARE).any())
