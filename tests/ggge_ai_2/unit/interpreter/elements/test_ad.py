"""The advertisement window, on frames of two different offers."""

import numpy as np
import pytest

from ggge_ai_2.interpreter.elements.detectors import AdDetector
from ggge_ai_2.screenmodel.contract import ModelElement
from tests.ggge_ai_2.dataset import cases, load_image

ADS = [case for case in cases() if case.screen == "ad_window"]
FRAME = (ModelElement.AD_FRAME, None)
CLOSE, MOVE = (ModelElement.AD_BUTTON, "close"), (ModelElement.AD_BUTTON, "move")


def _read(image: np.ndarray) -> list[tuple[ModelElement, str | None]]:
    return [(seen.element, seen.content) for seen in AdDetector().detect(image)]


@pytest.mark.parametrize("case", ADS, ids=lambda case: case.id)
def test_reads_the_frame_and_both_buttons_of_each_offer(case) -> None:
    assert _read(load_image(case)) == [FRAME, CLOSE, MOVE]


def test_the_picture_of_the_offer_does_not_matter() -> None:
    image = load_image(ADS[0]).copy()
    image[200:780, 400:1900] = 90

    assert _read(image) == [FRAME, CLOSE, MOVE]


def test_a_button_without_its_text_does_not_count() -> None:
    image = load_image(ADS[0]).copy()
    image[974:1016, 1330:1412] = image[974:1016, 1250:1332]

    assert _read(image) == [FRAME, CLOSE]
