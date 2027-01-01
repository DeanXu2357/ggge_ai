"""The parts of a notice: the small window in the middle of the screen.

The shape of the window comes first, then the shape, the color and the text of its buttons. The
buttons tell what the window does, so they tell the window. The title does not: '確認' is also the
start of '確認放棄' and '確認重試'.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.interpreter.elements.shape import SHAPE_DIRECTIONS, direction_edges, edge_near
from ggge_ai_2.interpreter.elements.text import read_text
from ggge_ai_2.interpreter.elements.weapon_info import SHIFT
from ggge_ai_2.screenmodel.contract import Rect

FRAME_SCORE = 0.8
BUTTON_SCORE = 0.8
# The blue of the right button, as OpenCV HSV. The labeled frames give (107-109, 192-197, 244-246).
# The gray of the left button gives (112, 80, 119).
BLUE_LOW = (100, 150, 200)
BLUE_HIGH = (118, 255, 255)
# The white text and the edge of the button are not blue.
BLUE_SHARE = 0.5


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
    GO_HOME = "go_home"


class NoticeMessage(StrEnum):
    UNIT_VACANCY = "unit_vacancy"
    TERRAIN_ADAPTABILITY = "terrain_adaptability"


# The boxes, in pixels of the key frames of the run 20261230-131219.
FRAME_BOX: Rect = (640, 162, 1720, 914)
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
    NoticePlace.CENTER: {
        NoticeButton.RETURN_TO_TITLE: (1112, 831, 1250, 869),
        NoticeButton.GO_HOME: (1095, 831, 1266, 869),
    },
}
BODY_INSET = (40, 115, 40, 605)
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


def notice_button(image: np.ndarray, place: NoticePlace) -> Outline:
    return outline(image, BUTTON_BOXES[place], f"notice_button_{place.value}")


def is_blue(image: np.ndarray, box: Rect) -> bool:
    left, top, right, bottom = box
    hsv = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2HSV)
    return float(np.mean(cv2.inRange(hsv, BLUE_LOW, BLUE_HIGH) > 0)) >= BLUE_SHARE


def notice_label(image: np.ndarray, place: NoticePlace) -> NoticeButton | None:
    """Return the button that the text at this place names, or None for an unknown text."""
    return read_text(image, LABEL_BOXES[place], "notice_label")


def notice_body(image: np.ndarray, frame: Rect) -> np.ndarray:
    """Return a copy of the message area inside a notice frame."""
    left, top, right, _ = frame
    pad_left, body_top, pad_right, body_bottom = BODY_INSET
    x0 = max(0, left + pad_left)
    x1 = min(image.shape[1], right - pad_right)
    y0 = max(0, top + body_top)
    y1 = min(image.shape[0], top + body_bottom)
    return image[y0:y1, x0:x1].copy()


def notice_message(image: np.ndarray) -> tuple[NoticeMessage, Rect] | None:
    message = read_text(image, MESSAGE_BOXES, "notice_message")
    return None if message is None else (message, MESSAGE_BOXES[message])
