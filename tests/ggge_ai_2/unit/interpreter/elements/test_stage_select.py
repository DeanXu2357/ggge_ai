"""The parts of the pages from the hall to the stages, on labeled frames."""

import numpy as np
import pytest

from ggge_ai_2.interpreter.elements.detectors import StageSelectDetector
from ggge_ai_2.screenmodel.contract import ModelElement
from tests.ggge_ai_2.dataset import cases, load_image

CASES = {case.id: case for case in cases()}


def _found(image: np.ndarray, element: ModelElement) -> list[str | None]:
    return [seen.content for seen in StageSelectDetector().detect(image) if seen.element is element]


def _image(case_id: str) -> np.ndarray:
    return load_image(CASES[case_id]).copy()


def test_finds_the_entrances_of_a_season_without_the_domination_battle() -> None:
    assert _found(_image("rec20261014-392"), ModelElement.ENTRANCE_CARD) == [
        "main_stage",
        "event",
        "upgrade_stages",
        "eternal_road",
        "master_league",
    ]


def test_reads_the_skip_button_that_has_no_tries_left() -> None:
    image = _image("rec20261014-1753")

    assert _found(image, ModelElement.STAGE_SKIP_BUTTON) == ["limit_reached"]


@pytest.mark.parametrize(
    "case_id", ["rec20261014-31", "rec20261014-392", "rec20261014-468", "rec20261014-1753"]
)
def test_finds_each_button_of_the_navigation_bar(case_id: str) -> None:
    assert _found(_image(case_id), ModelElement.NAV_BUTTON) == [
        "home",
        "enhance",
        "develop",
        "stage",
        "base",
        "supply",
        "menu",
    ]


def test_finds_each_button_at_the_left_of_the_hall() -> None:
    assert _found(_image("rec20261014-31"), ModelElement.HALL_SIDE_BUTTON) == [
        "notice",
        "reward",
        "mission",
        "shop",
    ]


def test_finds_the_strip_of_the_series() -> None:
    assert _found(_image("rec20261014-468"), ModelElement.SERIES_STRIP) == [None]
