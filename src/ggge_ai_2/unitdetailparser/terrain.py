from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import FactionLabel, Terrain, TerrainAdaptability
from ggge_ai_2.unitdetailparser.glyphs import Box, crop, similarity, templates

# The slots of '地形適性' from left to right, in pixels of a frame without the cutout shift.
# The places come from the ruled frames map20261112-35 to -39 and v2ab20261127-summary_0.
SLOTS = (
    Terrain.SPACE,
    Terrain.ATMOSPHERIC,
    Terrain.GROUND,
    Terrain.SURFACE,
    Terrain.UNDERWATER,
)
SLOT: Box = (564, 671, 638, 716)
SLOT_PITCH = 78
# The symbol in the right half of a slot.
SYMBOL: Box = (604, 675, 636, 712)
SYMBOL_MARGIN = 3
# Warning: the symbol '△' has two samples (map20261112-37 and run20261201-123714-943).
GRADES = {"circle": 3, "triangle": 2, "dash": 1}
SYMBOL_SCORE = 0.8

# The blue frame lies on the edge of its slot. Its slot has a cyan share of at least 0.39 and
# each other slot at most 0.08.
FRAME_REACH = 5
FRAME_HUES = (85, 105)
FRAME_SATURATION = 80
FRAME_VALUE = 200
FRAME_SHARE = 0.25

# Each label is one solid color with white text. The LV line of a unit of the player moves
# the label down, so the search covers both places.
FACTION_AREA: Box = (1108, 320, 1295, 444)
# The labels share the character '軍', and a whole label scores up to 0.895 on the wrong
# label. So the first character decides, and the color of the label must match too.
# The columns of the first character in the template, and the search margin around it.
FIRST_CHARACTER = (46, 80)
CHARACTER_MARGIN = 2
FACTION_SCORE = 0.8
# OpenCV hues (0 to 179).
FACTION_HUES = {
    FactionLabel.PLAYER: ((105, 120),),
    FactionLabel.ENEMY: ((0, 8), (172, 179)),
}
FACTION_SATURATION = 100
FACTION_SHARE = 0.5


def slot_box(box: Box, slot: int, dx: int) -> Box:
    left, top, right, bottom = box
    move = slot * SLOT_PITCH + dx
    return (left + move, top, right + move, bottom)


def read_terrain_adaptability(
    image: np.ndarray, unmatched: list[str], dx: int = 0
) -> TerrainAdaptability:
    grades: dict[Terrain, int | None] = {}
    for slot, terrain in enumerate(SLOTS):
        grades[terrain] = _grade(image, slot, dx)
        if grades[terrain] is None:
            unmatched.append(f"terrain_adaptability.{terrain.value}")
    framed = [
        terrain for slot, terrain in enumerate(SLOTS) if frame_share(image, slot, dx) >= FRAME_SHARE
    ]
    current = framed[0] if len(framed) == 1 else None
    if current is None:
        unmatched.append("terrain_adaptability.current")
    return TerrainAdaptability(grades, current)


def _grade(image: np.ndarray, slot: int, dx: int) -> int | None:
    left, top, right, bottom = slot_box(SYMBOL, slot, dx)
    area = cv2.cvtColor(
        crop(
            image,
            (
                left - SYMBOL_MARGIN,
                top - SYMBOL_MARGIN,
                right + SYMBOL_MARGIN,
                bottom + SYMBOL_MARGIN,
            ),
        ),
        cv2.COLOR_BGR2GRAY,
    )
    scores = {
        name: similarity(area, template) for name, template in templates("adaptability").items()
    }
    best = max(scores, key=lambda name: scores[name])
    return GRADES[best] if scores[best] >= SYMBOL_SCORE else None


def frame_share(image: np.ndarray, slot: int, dx: int) -> float:
    """Return the cyan share of the ring around the edge of the slot."""
    left, top, right, bottom = slot_box(SLOT, slot, dx)
    reach = FRAME_REACH
    area = crop(image, (left - reach, top - reach, right + reach, bottom + reach))
    hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
    cyan = (
        (hsv[:, :, 0] >= FRAME_HUES[0])
        & (hsv[:, :, 0] <= FRAME_HUES[1])
        & (hsv[:, :, 1] >= FRAME_SATURATION)
        & (hsv[:, :, 2] >= FRAME_VALUE)
    )
    ring = np.ones(cyan.shape, bool)
    ring[2 * reach : -2 * reach, 2 * reach : -2 * reach] = False
    return float(cyan[ring].mean())


# Warning: this reader knows only '我軍' and '敵軍'. No frame shows another label, for example
# the label of an NPC ally. Another label gives None, the same as an unread label. Add a
# template when a case shows a new label.
def read_faction_label(image: np.ndarray, unmatched: list[str], dx: int = 0) -> FactionLabel | None:
    left, top, right, bottom = FACTION_AREA
    area = crop(image, (left + dx, top, right + dx, bottom))
    matches = {label: faction_match(area, label) for label in FactionLabel}
    best = max(matches, key=lambda label: matches[label][0])
    score, color = matches[best]
    if score < FACTION_SCORE or color < FACTION_SHARE:
        unmatched.append("faction_label")
        return None
    return best


def faction_match(area: np.ndarray, label: FactionLabel) -> tuple[float, float]:
    """Find the label, then return the score of its first character and the share of its
    color."""
    template = templates("faction")[label.name.lower()]
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
    _, _, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED))
    height, width = template.shape
    left, right = FIRST_CHARACTER
    place = gray[
        max(0, y - CHARACTER_MARGIN) : y + height + CHARACTER_MARGIN,
        x + left - CHARACTER_MARGIN : x + right + CHARACTER_MARGIN,
    ]
    score = similarity(place, template[:, left:right])
    hsv = cv2.cvtColor(area[y : y + height, x : x + width], cv2.COLOR_BGR2HSV)
    color = np.zeros(hsv.shape[:2], bool)
    for low, high in FACTION_HUES[label]:
        color |= (hsv[:, :, 0] >= low) & (hsv[:, :, 0] <= high)
    color &= hsv[:, :, 1] >= FACTION_SATURATION
    return score, float(color.mean())
