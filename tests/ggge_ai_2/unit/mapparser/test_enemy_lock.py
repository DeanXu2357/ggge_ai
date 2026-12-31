from pathlib import Path

import cv2
import pytest

from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.mapparser.contract import MapReading, MapScope
from ggge_ai_2.mapparser.lattice import LatticeCell
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.unit.mapparser.readable_map import numbered_as_labeled
from tests.ggge_ai_2.unit.mapparser.scope import MODEL

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "enemy_lock"


def _read(name: str) -> MapReading:
    image = cv2.imread(str(FIXTURES / name))
    assert image is not None
    judgment = MODEL.judge([found for detector in DETECTORS for found in detector.detect(image)])
    assert judgment.map is not None
    scope = MapScope(judgment.occlusion, judgment.map.chevrons)
    reading = numbered_as_labeled(OpenCvMapParser().parse(Frame(image, 0.0, 0), scope))
    assert reading is not None
    return reading


@pytest.mark.parametrize(
    ("name", "cell"),
    [("r015614-029348.png", (1, 5)), ("r015614-032624.png", (11, 2))],
)
def test_reads_the_lock_on_dark_ground(name: str, cell: LatticeCell) -> None:
    reading = _read(name)

    assert reading.enemy_panel is not None
    assert [unit.pos for unit in reading.units if unit.enemy_selected] == [cell]


def test_reads_no_lock_from_the_tint_of_a_large_move_range() -> None:
    reading = _read("r101654-000104.png")

    assert reading.enemy_panel is not None
    assert [unit.pos for unit in reading.units if unit.enemy_selected] == []
