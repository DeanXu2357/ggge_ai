from __future__ import annotations

from ggge_ai_2.belief.contract import MapReading, Sensed
from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.planner.map_view import view_of
from ggge_ai_2.uisim.contract import UiScreen
from tests.ggge_ai_2.unit.planner.survey_scenes import OVERVIEW, STAGE, board, panel, still, unit

MENU = UiScreen.SELECT_ACTION_IN_BATTLE


def control_of(screen: UiScreen, reading: MapReading) -> bool | None:
    (seen,) = view_of(Sensed(still(1.0), screen, map=reading), STAGE).units
    return seen.controllable


def test_the_unit_that_the_command_menu_selects_is_controllable():
    # Run 20261219-045333: a tap on an ally without a chevron reading opened its menu.
    selected = unit(ScreenCell((1, 1)), controllable=None, selected=True)

    assert control_of(MENU, board(5, 3, (selected,), ally_panel=panel(2))) is True


def test_a_unit_selected_on_the_overview_keeps_the_control_state_that_the_frame_shows():
    selected = unit(ScreenCell((1, 1)), controllable=None, selected=True)

    assert control_of(OVERVIEW, board(5, 3, (selected,), ally_panel=panel(2))) is None


def test_an_enemy_lock_makes_the_unit_not_controllable():
    locked = unit(ScreenCell((1, 1)), controllable=None, enemy_selected=True)

    assert control_of(OVERVIEW, board(5, 3, (locked,), enemy_panel=panel(1))) is False
