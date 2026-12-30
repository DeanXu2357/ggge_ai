"""The parts of the pages from the hall to the sortie preparation, on labeled frames."""

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.elements.detectors import StageSelectDetector
from ggge_ai_2.interpreter.elements.stage_select import (
    PAGE_BUTTON_BOX,
    SORTIE_BUTTON_BOX,
    SORTIE_COST_BOX,
)
from ggge_ai_2.screenmodel.contract import ModelElement, Rect
from tests.ggge_ai_2.dataset import cases, load_image

CASES = {case.id: case for case in cases()}


def _found(image: np.ndarray, element: ModelElement) -> list[str | None]:
    return [seen.content for seen in StageSelectDetector().detect(image) if seen.element is element]


def _image(case_id: str) -> np.ndarray:
    return load_image(CASES[case_id]).copy()


def _cover(image: np.ndarray, box: Rect) -> None:
    left, top, right, bottom = box
    cv2.rectangle(image, (left, top), (right, bottom), (60, 40, 30), -1)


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


def test_finds_each_part_of_the_sortie_preparation() -> None:
    image = _image("rec20261014-441")

    assert _found(image, ModelElement.SQUAD_BUTTON) == ["squad_1"]
    assert _found(image, ModelElement.UNIT_BLOCK) == ["1", "2", "3", "4", "5"]
    assert _found(image, ModelElement.FORMATION_BUTTON) == [
        "swap_position",
        "equip_op",
        "edit_all",
        "auto_edit",
    ]
    assert _found(image, ModelElement.SORTIE_BUTTON) == ["sortie"]


def test_a_button_without_its_text_has_no_content() -> None:
    image = _image("rec20261014-441")
    _cover(image, (1830, 950, 1960, 1015))

    assert _found(image, ModelElement.SORTIE_BUTTON) == [None]


@pytest.mark.parametrize(
    ("case_id", "box", "element"),
    [
        ("rec20261014-441", SORTIE_BUTTON_BOX, ModelElement.SORTIE_BUTTON),
        ("rec20261014-1753", PAGE_BUTTON_BOX, ModelElement.PAGE_BUTTON),
    ],
)
def test_a_text_without_the_shape_of_its_button_is_no_button(
    case_id: str, box: Rect, element: ModelElement
) -> None:
    image = _image(case_id)
    left, top, right, bottom = box
    text = image[top + 25 : bottom - 25, left + 80 : right - 80].copy()
    _cover(image, box)
    image[top + 25 : bottom - 25, left + 80 : right - 80] = text

    assert _found(image, element) == []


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


def test_each_pilot_block_lies_in_its_unit_block() -> None:
    seen = StageSelectDetector().detect(_image("rec20261014-441"))
    units = {part.content: part.box for part in seen if part.element is ModelElement.UNIT_BLOCK}
    pilots = {part.content: part.box for part in seen if part.element is ModelElement.PILOT_BLOCK}

    assert pilots.keys() == units.keys()
    for number, (left, top, right, bottom) in pilots.items():
        unit = units[number]
        assert unit[0] < left < right < unit[2] and unit[1] < top < bottom < unit[3]


def test_a_sortie_button_without_a_cost_gives_no_cost() -> None:
    assert _found(_image("rec20261014-441"), ModelElement.SORTIE_COST) == []


def test_reads_a_cost_of_two_digits() -> None:
    # No labeled frame shows a cost on the sortie button. The stage page writes it in the same font.
    image = _image("rec20261014-441")
    left, top, _, _ = SORTIE_COST_BOX
    cost = _image("rec20261014-1753")[692:728, 1720:1780]
    image[top : top + 36, left : left + 60] = cost

    assert _found(image, ModelElement.SORTIE_COST) == ["10"]
