from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.elements.description_panel import PANEL_BOX, description_panel
from ggge_ai_2.mapparser.contract import MapScope
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import Case, cases, load_image

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures" / "decoded"
CASES = [case for case in cases() if load_image(case).shape[:2] == (1080, 2340)]
# The battle prep screen shows the panel while the player chooses a support action.
SUPPORT_ACTION = "rec20261014-1079"


def _shows_panel(case: Case) -> bool:
    return (
        case.screen.startswith(("select_weapon_in", "select_skill_in")) or case.id == SUPPORT_ACTION
    )


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_finds_the_panel_only_on_the_screens_that_show_it(case: Case) -> None:
    expected = (PANEL_BOX,) if _shows_panel(case) else ()

    assert description_panel(load_image(case)) == expected


@pytest.mark.parametrize("shift", [-33, 33])
def test_finds_a_panel_that_the_display_cutout_moves(shift: int) -> None:
    image = load_image(next(case for case in CASES if case.id == SUPPORT_ACTION))
    moved = cv2.warpAffine(image, np.array([[1.0, 0, shift], [0, 1, 0]]), (2340, 1080))
    left, top, right, bottom = PANEL_BOX

    assert description_panel(moved) == ((left + shift, top, right + shift, bottom),)


# Frame 3149483 of run 20261231-051619, moved so that a grid line of the map lies on the left
# side of the panel. The frame shows no panel.
def test_a_grid_line_is_no_panel_and_the_mark_behind_it_reads() -> None:
    image = cv2.imread(str(FIXTURES / "grid_line_at_description_panel.jpg"))
    assert image is not None

    assert description_panel(image) == ()
    reading = OpenCvMapParser().parse(Frame(image, 0.0, 0), MapScope((), False))
    assert reading is not None and reading.tap_mark is not None
    assert reading.places[reading.tap_mark.cell].center == pytest.approx((1612, 586), abs=2)
