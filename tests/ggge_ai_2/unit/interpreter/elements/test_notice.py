from __future__ import annotations

import numpy as np
import pytest

from ggge_ai_2.interpreter.elements.detectors import NoticeDetector
from ggge_ai_2.screenmodel.contract import ModelElement
from tests.ggge_ai_2.dataset import cases, load_image

FRAME = (ModelElement.NOTICE_FRAME, None)
TITLE, CODE = ModelElement.NOTICE_TITLE, ModelElement.NOTICE_ERROR_CODE
LEFT, RIGHT = ModelElement.NOTICE_LEFT_BUTTON, ModelElement.NOTICE_RIGHT_BUTTON
CENTER = ModelElement.NOTICE_CENTER_BUTTON
READ = {
    "retry_battle_check": [FRAME, (TITLE, "retry"), (LEFT, "cancel"), (RIGHT, "retry")],
    "give_up_battle_check": [FRAME, (TITLE, "give_up"), (LEFT, "cancel"), (RIGHT, "give_up")],
    "unit_vacancy_check": [
        FRAME,
        (TITLE, "confirm"),
        (LEFT, "cancel"),
        (RIGHT, "sortie"),
        (ModelElement.NOTICE_MESSAGE, "unit_vacancy"),
    ],
    "terrain_adaptability_check": [
        FRAME,
        (TITLE, "confirm"),
        (LEFT, "cancel"),
        (RIGHT, "sortie"),
        (ModelElement.NOTICE_MESSAGE, "terrain_adaptability"),
    ],
    "error_300_notify": [
        FRAME,
        (TITLE, "error"),
        (CENTER, "return_to_title"),
        (CODE, "300"),
    ],
    "download_check": [FRAME, (TITLE, "download"), (LEFT, "cancel"), (RIGHT, "download")],
    "resume_battle_check": [
        FRAME,
        (TITLE, "resume_battle"),
        (LEFT, "leave"),
        (RIGHT, "sortie_again"),
    ],
}
# Windows with the same shape and the same places of the buttons, but with other titles.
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
def test_reads_the_parts_that_the_title_gives(screen: str) -> None:
    assert _read(_image(screen)) == READ[screen]


@pytest.mark.parametrize("screen", sorted(SAME_SHAPE))
def test_gives_no_buttons_for_a_window_with_another_title(screen: str) -> None:
    assert _read(_image(screen)) == [FRAME]


def test_reads_the_text_of_the_button_and_not_only_the_title() -> None:
    image = _image("retry_battle_check").copy()
    image[826:874, 1200:1540] = _image("download_check")[826:874, 1200:1540]

    assert _read(image) == [FRAME, (TITLE, "retry"), (LEFT, "cancel"), (RIGHT, "download")]


def test_gives_a_button_without_content_when_its_text_is_unknown() -> None:
    image = _image("retry_battle_check").copy()
    image[826:874, 1300:1440] = image[826:874, 1220:1221]

    assert _read(image) == [FRAME, (TITLE, "retry"), (LEFT, "cancel"), (RIGHT, None)]


def test_gives_nothing_without_the_window_frame() -> None:
    image = _image("retry_battle_check").copy()
    image[270:770, 600:1760] = 0
    image[:200] = 0
    image[880:] = 0

    assert _read(image) == []


def test_finds_the_window_that_a_display_cutout_moves_sideways() -> None:
    image = np.roll(_image("error_300_notify"), -33, axis=1)

    assert _read(image) == READ["error_300_notify"]
