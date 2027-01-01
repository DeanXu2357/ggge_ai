from __future__ import annotations

import numpy as np
import pytest

from ggge_ai_2.interpreter.elements import detectors
from ggge_ai_2.interpreter.elements.detectors import NoticeDetector
from ggge_ai_2.interpreter.elements.notice import (
    BODY_INSET,
    BUTTON_BOXES,
    NoticePlace,
    Outline,
    notice_body,
    notice_frame,
)
from ggge_ai_2.screenmodel.contract import ModelElement
from tests.ggge_ai_2.dataset import cases, load_image

FRAME = (ModelElement.NOTICE_FRAME, None)
LEFT, RIGHT = ModelElement.NOTICE_LEFT_BUTTON, ModelElement.NOTICE_RIGHT_BUTTON
CENTER = ModelElement.NOTICE_CENTER_BUTTON
READ = {
    "retry_battle_check": [FRAME, (LEFT, "cancel"), (RIGHT, "retry")],
    "give_up_battle_check": [FRAME, (LEFT, "cancel"), (RIGHT, "give_up")],
    "unit_vacancy_check": [
        FRAME,
        (LEFT, "cancel"),
        (RIGHT, "sortie"),
        (ModelElement.NOTICE_MESSAGE, "unit_vacancy"),
    ],
    "terrain_adaptability_check": [
        FRAME,
        (LEFT, "cancel"),
        (RIGHT, "sortie"),
        (ModelElement.NOTICE_MESSAGE, "terrain_adaptability"),
    ],
    "error_300_notify": [FRAME, (CENTER, "return_to_title")],
    "data_update_notify": [FRAME, (CENTER, "return_to_title")],
    "day_change_notify": [FRAME, (CENTER, "go_home")],
    "download_check": [FRAME, (LEFT, "cancel"), (RIGHT, "download")],
    "resume_battle_check": [
        FRAME,
        (LEFT, "leave"),
        (RIGHT, "sortie_again"),
    ],
}
# Windows with the same shape and the same places of the buttons, but with other actions.
SAME_SHAPE = {
    "mech_promote_check",
    "mech_promote_preview",
    "product_detail",
    "skip_stage_overlay",
    "supporter_promote_check",
}


def _read(image: np.ndarray) -> list[tuple[ModelElement, str | None]]:
    return [(seen.element, seen.content) for seen in NoticeDetector().detect(image)]


def _image(screen: str) -> np.ndarray:
    return load_image(next(case for case in cases() if case.screen == screen))


@pytest.mark.parametrize("screen", READ)
def test_reads_the_parts_of_the_window(screen: str) -> None:
    assert _read(_image(screen)) == READ[screen]


@pytest.mark.parametrize("screen", sorted(SAME_SHAPE))
def test_gives_no_known_action_for_another_window_of_the_same_shape(screen: str) -> None:
    actions = {content for element, content in _read(_image(screen)) if element is not LEFT}

    assert actions == {None}


@pytest.mark.parametrize("screen", READ)
def test_reads_the_same_parts_without_the_title(screen: str) -> None:
    image = _image(screen).copy()
    image[215:261, 1000:1360] = image[215:261, 999:1000]

    assert _read(image) == READ[screen]


def test_gives_no_right_button_when_it_is_not_blue() -> None:
    image = _image("give_up_battle_check").copy()
    image[784:916, 1184:1564] = image[784:916, 1184:1564].min(axis=2, keepdims=True)

    assert _read(image) == [FRAME, (LEFT, "cancel")]


def test_reads_the_text_of_the_button() -> None:
    image = _image("retry_battle_check").copy()
    image[826:874, 1200:1540] = _image("download_check")[826:874, 1200:1540]

    assert _read(image) == [FRAME, (LEFT, "cancel"), (RIGHT, "download")]


def test_gives_a_button_without_content_when_its_text_is_unknown() -> None:
    image = _image("retry_battle_check").copy()
    image[826:874, 1300:1440] = image[826:874, 1220:1221]

    assert _read(image) == [FRAME, (LEFT, "cancel"), (RIGHT, None)]


def test_gives_nothing_without_the_window_frame() -> None:
    image = _image("retry_battle_check").copy()
    image[270:770, 600:1760] = 0
    image[:200] = 0
    image[880:] = 0

    assert _read(image) == []


def test_finds_the_window_that_a_display_cutout_moves_sideways() -> None:
    image = np.roll(_image("error_300_notify"), -33, axis=1)

    assert _read(image) == READ["error_300_notify"]


def test_reports_all_matching_buttons_without_filtering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image = _image("data_update_notify")

    def fake_button(_image: np.ndarray, place: NoticePlace) -> Outline:
        score = 0.95 if place in (NoticePlace.LEFT, NoticePlace.CENTER) else 0.3
        return Outline(score, BUTTON_BOXES[place])

    monkeypatch.setattr(detectors, "notice_button", fake_button)

    elements = [element for element, _ in _read(image)]
    assert LEFT in elements and CENTER in elements


def test_crops_the_body_inside_the_notice_frame_and_follows_horizontal_roll() -> None:
    image = _image("data_update_notify")
    frame = notice_frame(image)
    shifted = np.roll(image, -25, axis=1)
    shifted_frame = notice_frame(shifted)
    pad_left, body_top, pad_right, body_bottom = BODY_INSET

    crop = notice_body(image, frame.box)
    shifted_crop = notice_body(shifted, shifted_frame.box)

    assert crop.shape[:2] == (
        body_bottom - body_top,
        (frame.box[2] - frame.box[0]) - pad_left - pad_right,
    )
    assert np.array_equal(shifted_crop, crop)
