"""Device frames that test the chevron reading (#140).

r19-849461: the jet at the cell of 'JET' has white wings that match the outer tips of the
chevron arms. The cell below the jet is empty in the game: the map has 28 units, and the frames
read at the end of the run show the cell empty.

r220650-*: the camera stays still at the end of run 20261218-220650. The units that show a
chevron show it in all 701 frames of that stretch. The chevron moves down and up, and the role
icon below it hides more of it as it moves down. 089046 shows the chevron at its highest
place, 086627 at its lowest place.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path

import cv2
import pytest

from ggge_ai_2.interpreter.elements.detectors import DETECTORS
from ggge_ai_2.mapparser.contract import MapReading, MapScope, ScreenPoint, UnitReading, ViewCell
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.screenmodel.definition_model import DefinitionScreenModel
from ggge_ai_2.screenmodel.screens import SCREENS, load_definitions
from ggge_ai_2.stream.contract import Frame

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "chevron"
MODEL = DefinitionScreenModel(load_definitions(SCREENS))
PARSER = OpenCvMapParser()

BODY = "r19-849461.png"
JET: ScreenPoint = (1619, 303)
BELOW_JET: ScreenPoint = (1624, 420)


@dataclass(frozen=True)
class Shown:
    """A unit that shows its chevron."""

    file: str
    phase: str
    icon: str
    unit: ScreenPoint


SHOWN = [
    Shown(BODY, "highest", "shield", JET),
    *(
        Shown(file, phase, icon, unit)
        for file, phase in (("r220650-089046.png", "highest"), ("r220650-086627.png", "lowest"))
        for icon, unit in (("sword", (608, 353)), ("shield", (856, 353)), ("bullet", (982, 240)))
    ),
]


@functools.cache
def _read(file: str) -> MapReading:
    image = cv2.imread(str(FIXTURES / file))
    assert image is not None, file
    judgment = MODEL.judge([found for detector in DETECTORS for found in detector.detect(image)])
    assert judgment.map is not None, file
    reading = PARSER.parse(
        Frame(image, 0.0, 0), MapScope(judgment.occlusion, judgment.map.chevrons)
    )
    assert reading is not None, file
    return reading


def _cell(reading: MapReading, point: ScreenPoint) -> ViewCell:
    return min(
        reading.places,
        key=lambda cell: (
            (reading.places[cell].center[0] - point[0]) ** 2
            + (reading.places[cell].center[1] - point[1]) ** 2
        ),
    )


def _on(reading: MapReading, cell: ViewCell) -> list[UnitReading]:
    return [
        unit
        for unit in reading.units
        if unit.pos[0] <= cell[0] < unit.pos[0] + unit.size[0]
        and unit.pos[1] <= cell[1] < unit.pos[1] + unit.size[1]
    ]


@pytest.mark.xdist_group(f"chevron-{BODY}")
def test_reads_no_unit_on_the_empty_cell_below_a_white_body() -> None:
    reading = _read(BODY)

    assert _on(reading, _cell(reading, BELOW_JET)) == []


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            case,
            id=f"{case.file}-{case.phase}-{case.icon}",
            marks=pytest.mark.xdist_group(f"chevron-{case.file}"),
        )
        for case in SHOWN
    ],
)
def test_reads_the_chevron_at_each_place_under_each_role_icon(case: Shown) -> None:
    reading = _read(case.file)

    assert [unit.controllable for unit in _on(reading, _cell(reading, case.unit))] == [True]
