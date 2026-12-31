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
from ggge_ai_2.mapparser.contract import MapReading, MapScope, ScreenPoint, UnitReading
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell, read_lattice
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
def _read(file: str) -> tuple[MapReading, Lattice]:
    image = cv2.imread(str(FIXTURES / file))
    assert image is not None, file
    judgment = MODEL.judge([found for detector in DETECTORS for found in detector.detect(image)])
    assert judgment.map is not None, file
    reading = PARSER.parse(
        Frame(image, 0.0, 0), MapScope(judgment.occlusion, judgment.map.chevrons)
    )
    lattice = read_lattice(image)
    assert reading is not None and lattice is not None, file
    return reading, lattice


def _cell(file: str, point: ScreenPoint) -> LatticeCell:
    """Return the screen cell at the point. The cell can be outside the readable cells: the area
    of the enemy panel holds a unit of the r220650 frames."""
    reading, lattice = _read(file)
    known, place = next(iter(reading.places.items()))
    anchor, cell = lattice.cell_at(place.center), lattice.cell_at(point)
    assert anchor is not None and cell is not None, file
    return cell[0] - anchor[0] + known[0], cell[1] - anchor[1] + known[1]


def _on(reading: MapReading, cell: LatticeCell) -> list[UnitReading]:
    return [
        unit
        for unit in reading.units
        if unit.pos[0] <= cell[0] < unit.pos[0] + unit.size[0]
        and unit.pos[1] <= cell[1] < unit.pos[1] + unit.size[1]
    ]


@pytest.mark.xdist_group(f"chevron-{BODY}")
def test_reads_no_unit_on_the_empty_cell_below_a_white_body() -> None:
    reading, _ = _read(BODY)

    assert _on(reading, _cell(BODY, BELOW_JET)) == []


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
    reading, _ = _read(case.file)

    assert [unit.controllable for unit in _on(reading, _cell(case.file, case.unit))] == [True]
