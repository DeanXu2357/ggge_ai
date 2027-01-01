"""The parts of a notice: the small window in the middle of the screen.

The shape of the window comes first, then the outline of its title, then the shape and the text
of its buttons. Many windows have the same buttons in the same places, so the buttons alone do
not tell the window.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

import numpy as np

from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.interpreter.elements.shape import SHAPE_DIRECTIONS, direction_edges, edge_near
from ggge_ai_2.interpreter.elements.text import read_text
from ggge_ai_2.interpreter.elements.weapon_info import SHIFT
from ggge_ai_2.screenmodel.contract import Rect

FRAME_SCORE = 0.8
# The title of another window of this shape gives up to 0.78 (rec20261014-126).
TITLE_SCORE = 0.9
BUTTON_SCORE = 0.8


class NoticeTitle(StrEnum):
    RETRY = "retry"
    GIVE_UP = "give_up"
    ERROR = "error"
    DOWNLOAD = "download"
    RESUME_BATTLE = "resume_battle"
    CONFIRM = "confirm"


class NoticePlace(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    CENTER = "center"


class NoticeButton(StrEnum):
    CANCEL = "cancel"
    LEAVE = "leave"
    RETRY = "retry"
    GIVE_UP = "give_up"
    DOWNLOAD = "download"
    SORTIE = "sortie"
    SORTIE_AGAIN = "sortie_again"
    RETURN_TO_TITLE = "return_to_title"


class ErrorCode(StrEnum):
    SESSION = "300"


class NoticeMessage(StrEnum):
    UNIT_VACANCY = "unit_vacancy"
    TERRAIN_ADAPTABILITY = "terrain_adaptability"


# The places of the buttons in the window of each title.
PLACES: Mapping[NoticeTitle, tuple[NoticePlace, ...]] = {
    NoticeTitle.RETRY: (NoticePlace.LEFT, NoticePlace.RIGHT),
    NoticeTitle.GIVE_UP: (NoticePlace.LEFT, NoticePlace.RIGHT),
    NoticeTitle.ERROR: (NoticePlace.CENTER,),
    NoticeTitle.DOWNLOAD: (NoticePlace.LEFT, NoticePlace.RIGHT),
    NoticeTitle.RESUME_BATTLE: (NoticePlace.LEFT, NoticePlace.RIGHT),
    NoticeTitle.CONFIRM: (NoticePlace.LEFT, NoticePlace.RIGHT),
}

# The boxes, in pixels of the key frames of the run 20261230-131219.
FRAME_BOX: Rect = (640, 162, 1720, 914)
TITLE_BOXES: Mapping[NoticeTitle, Rect] = {
    NoticeTitle.RETRY: (1095, 215, 1266, 261),
    NoticeTitle.GIVE_UP: (1095, 215, 1266, 261),
    NoticeTitle.ERROR: (1137, 215, 1225, 261),
    NoticeTitle.DOWNLOAD: (1137, 215, 1225, 261),
    NoticeTitle.RESUME_BATTLE: (1034, 215, 1327, 261),
    NoticeTitle.CONFIRM: (1137, 215, 1225, 261),
}
BUTTON_BOXES: Mapping[NoticePlace, Rect] = {
    NoticePlace.LEFT: (806, 784, 1176, 916),
    NoticePlace.RIGHT: (1184, 784, 1560, 916),
    NoticePlace.CENTER: (994, 784, 1372, 916),
}
LABEL_BOXES: Mapping[NoticePlace, Mapping[NoticeButton, Rect]] = {
    NoticePlace.LEFT: {
        NoticeButton.CANCEL: (956, 831, 1028, 869),
        NoticeButton.LEAVE: (957, 831, 1028, 869),
    },
    NoticePlace.RIGHT: {
        NoticeButton.RETRY: (1333, 831, 1405, 869),
        NoticeButton.GIVE_UP: (1333, 831, 1405, 869),
        NoticeButton.DOWNLOAD: (1333, 831, 1405, 870),
        NoticeButton.SORTIE: (1333, 831, 1405, 869),
        NoticeButton.SORTIE_AGAIN: (1300, 831, 1438, 870),
    },
    NoticePlace.CENTER: {NoticeButton.RETURN_TO_TITLE: (1112, 831, 1250, 869)},
}
ERROR_CODE_BOXES: Mapping[ErrorCode, Rect] = {ErrorCode.SESSION: (1062, 408, 1299, 445)}
MESSAGE_BOXES: Mapping[NoticeMessage, Rect] = {
    NoticeMessage.UNIT_VACANCY: (1062, 344, 1288, 380),
    NoticeMessage.TERRAIN_ADAPTABILITY: (910, 319, 1438, 355),
}


@dataclass(frozen=True)
class Outline:
    """How well a template fits: the share of its edges that lie on an edge of the image."""

    score: float
    box: Rect


def outline(image: np.ndarray, box: Rect, name: str) -> Outline:
    """Return the best fit of the outline 'name' near 'box'."""
    left, top, right, bottom = box
    # The window moves only sideways. See 'SHIFT'.
    labels = direction_edges(image[top:bottom, left - SHIFT : right + SHIFT])
    shape = template(name)
    hits = np.zeros(2 * SHIFT + 1)
    for direction in range(1, SHAPE_DIRECTIONS + 1):
        rows, columns = np.nonzero(shape == direction)
        near = edge_near(labels, direction)
        for dx in range(len(hits)):
            hits[dx] += np.count_nonzero(near[rows, columns + dx])
    dx = int(np.argmax(hits)) - SHIFT
    return Outline(
        float(hits.max() / np.count_nonzero(shape)),
        (left + dx, top, right + dx, bottom),
    )


def notice_frame(image: np.ndarray) -> Outline:
    return outline(image, FRAME_BOX, "notice_frame")


def notice_title(image: np.ndarray) -> tuple[NoticeTitle, Outline]:
    fits = {
        title: outline(image, box, f"notice_title_{title.value}")
        for title, box in TITLE_BOXES.items()
    }
    best = max(fits, key=lambda title: fits[title].score)
    return best, fits[best]


def notice_button(image: np.ndarray, place: NoticePlace) -> Outline:
    return outline(image, BUTTON_BOXES[place], f"notice_button_{place.value}")


def notice_label(image: np.ndarray, place: NoticePlace) -> NoticeButton | None:
    """Return the button that the text at this place names, or None for an unknown text."""
    return read_text(image, LABEL_BOXES[place], "notice_label")


def notice_error_code(image: np.ndarray) -> tuple[ErrorCode, Rect] | None:
    code = read_text(image, ERROR_CODE_BOXES, "notice_error_code")
    return None if code is None else (code, ERROR_CODE_BOXES[code])


def notice_message(image: np.ndarray) -> tuple[NoticeMessage, Rect] | None:
    message = read_text(image, MESSAGE_BOXES, "notice_message")
    return None if message is None else (message, MESSAGE_BOXES[message])
