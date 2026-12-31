from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.mapparser.contract import MapScope, Rect
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.mapparser.region import HUD_SLACK
from ggge_ai_2.mapparser.text_line import LINE_CENTER, read_text_line
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import cases, load_image
from tests.ggge_ai_2.unit.mapparser.scope import scope_of

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "decoded"
CASES = {case.id: case for case in cases()}


# The lines are '敵軍全滅' on grass, '擊敗6架敵軍', and '敵軍全滅 / 第三軍全滅'.
@pytest.mark.parametrize(
    ("case_id", "line"),
    [
        ("map20261112-6", (1116, 92, 1245, 120)),
        ("map20261112-26", (1089, 92, 1273, 120)),
        ("map20261112-31", (1012, 92, 1349, 120)),
    ],
)
def test_reads_a_line_of_any_length(case_id: str, line: Rect) -> None:
    case = CASES[case_id]

    read = read_text_line(load_image(case), scope_of(case).occluded)

    assert read is not None
    assert np.abs(np.subtract(read, line)).max() <= 4


# White terrain, a gray building and a white unit, at the middle of a cell.
@pytest.mark.parametrize(
    ("case_id", "center"),
    [
        ("map20261112-29", (1930, 439)),
        ("map20261112-1", (2162, 228)),
        ("map20261112-17", (1395, 752)),
    ],
)
def test_white_objects_on_the_map_are_no_line(case_id: str, center: tuple[int, int]) -> None:
    image = load_image(CASES[case_id])
    dx, dy = center[0] - LINE_CENTER[0], center[1] - LINE_CENTER[1]
    moved = cv2.warpAffine(image, np.array([[1.0, 0, -dx], [0, 1, -dy]]), (2340, 1080))

    assert read_text_line(moved, ()) is None


def test_no_cell_under_the_line_is_readable() -> None:
    image = cv2.imread(str(FIXTURES / "tap_mark_under_text.jpg"))
    assert image is not None
    scope = MapScope((), False)
    line = read_text_line(image, scope.occluded)
    assert line is not None
    left, top, right, bottom = line

    reading = OpenCvMapParser().parse(Frame(image, 0.0, 0), scope)

    assert reading is not None
    for place in reading.places.values():
        xs, ys = zip(*place.corners, strict=True)
        inset_x, inset_y = ((max(v) - min(v)) * HUD_SLACK + 1 for v in (xs, ys))
        assert (
            max(xs) - inset_x <= left
            or min(xs) + inset_x >= right
            or max(ys) - inset_y <= top
            or min(ys) + inset_y >= bottom
        )
