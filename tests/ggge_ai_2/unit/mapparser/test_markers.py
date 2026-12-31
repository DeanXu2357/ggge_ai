import functools

import pytest

from ggge_ai_2.mapparser.contract import Marker
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell, read_lattice
from ggge_ai_2.mapparser.markers import read_markers
from ggge_ai_2.mapparser.topview import top_view
from ggge_ai_2.mapparser.units import covered
from tests.ggge_ai_2.dataset import Case, load_image
from tests.ggge_ai_2.unit.mapparser.scope import scope_of
from tests.ggge_ai_2.unit.mapparser.test_lattice import GRID_CASES

# The game draws the move range after the player selects a unit to move.
MOVE_SCREENS = frozenset({"select_action_in_battle"})
UNIT_SCREENS = MOVE_SCREENS | {
    "select_skill_in_battle",
    "select_weapon_in_battle",
    "select_weapon_in_battle_response",
    "select_weapon_in_attack_prepare",
}
WEAPON_SCREENS = frozenset(
    {
        "select_weapon_in_battle",
        "select_weapon_in_battle_response",
        "select_weapon_in_attack_prepare",
    }
)

MOVE_CASES = [case for case in GRID_CASES if case.screen in MOVE_SCREENS]
NO_UNIT_CASES = [case for case in GRID_CASES if case.screen not in UNIT_SCREENS]
NO_WEAPON_CASES = [case for case in GRID_CASES if case.screen not in WEAPON_SCREENS]


CASES_BY_ID = {case.id: case for case in GRID_CASES}


def _read(case: Case) -> dict[LatticeCell, frozenset[Marker]]:
    return _read_by_id(case.id)


# Keyed by the case ID because a Case holds a dict and does not hash.
@functools.cache
def _read_by_id(case_id: str) -> dict[LatticeCell, frozenset[Marker]]:
    case = CASES_BY_ID[case_id]
    image = load_image(case)
    lattice = read_lattice(image)
    assert lattice is not None
    return read_markers(
        image, top_view(image, lattice, scope_of(case).occluded), _given(case, lattice)
    )


def _given(case: Case, lattice: Lattice) -> frozenset[LatticeCell]:
    rects = scope_of(case).occluded
    return frozenset(cell for cell in lattice.cells() if not covered(lattice.center(cell), rects))


def _marked(case: Case, marker: Marker) -> set[LatticeCell]:
    return {cell for cell, found in _read(case).items() if marker in found}


def _params(cases_list: list[Case]) -> list[object]:
    return [
        pytest.param(case, id=case.id, marks=pytest.mark.xdist_group(f"markers-{case.id}"))
        for case in cases_list
    ]


@pytest.mark.parametrize("case", _params(GRID_CASES))
def test_reads_each_given_cell(case: Case) -> None:
    lattice = read_lattice(load_image(case))
    assert lattice is not None

    assert set(_read(case)) == _given(case, lattice)


@pytest.mark.parametrize("case", _params(MOVE_CASES))
def test_reads_a_move_range_on_the_move_screen(case: Case) -> None:
    assert _marked(case, Marker.MOVE_RANGE)


@pytest.mark.parametrize("case", _params(NO_UNIT_CASES))
def test_reads_no_move_range_and_no_threat_where_no_unit_is_selected(case: Case) -> None:
    assert not _marked(case, Marker.MOVE_RANGE)
    assert not _marked(case, Marker.THREAT)


@pytest.mark.parametrize("case", _params(NO_WEAPON_CASES))
def test_reads_no_weapon_range_outside_the_weapon_screens(case: Case) -> None:
    assert not _marked(case, Marker.WEAPON_RANGE)


@pytest.mark.parametrize("case", _params(GRID_CASES))
def test_a_threat_is_inside_the_move_range(case: Case) -> None:
    assert _marked(case, Marker.THREAT) <= _marked(case, Marker.MOVE_RANGE)
