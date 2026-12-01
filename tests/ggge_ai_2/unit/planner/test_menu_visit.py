from __future__ import annotations

from pathlib import Path

import numpy as np

from ggge_ai_2.belief.contract import (
    Belief,
    MapReading,
    MechPanel,
    NameTemplate,
    PanelIcon,
    PilotPanel,
    PilotState,
    Sensed,
    UiBasis,
    UiSource,
    UnitDetailReading,
    UnitPanel,
)
from ggge_ai_2.planner.map_moves import UiAction, Wait
from ggge_ai_2.planner.menu_visit import MenuVisit, MenuVisitDone
from ggge_ai_2.planner.summary_visit import VisitMissed
from ggge_ai_2.planner.unit_visit import UnitVisit
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiScreen, UiState
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
UISIM = ChartUiSim(load_chart(STAGES))
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
MENU = UiScreen.SELECT_ACTION_IN_BATTLE
SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
PANEL_TAP = "select_action_in_battle__ally_panel_tap"
NAME = NameTemplate(np.ones((4, 4), np.uint8))


def panel(icon: PanelIcon | None = PanelIcon.RED, hp: int = 5000) -> UnitPanel:
    return UnitPanel(
        MechPanel(icon, NAME, hp, 120, None, None, None),
        PilotPanel(PanelIcon.YELLOW, NAME, 0, 12, PilotState.NORMAL, None, 1),
    )


class Run:
    """Give the visit one sense at a time, as the planner does."""

    def __init__(self) -> None:
        unit = UnitVisit((2, 3), UISIM, BfsUiSearch(UISIM), start=10, deadline=5.0)
        self.visit = MenuVisit(unit)
        self.history: tuple[Sensed, ...] = ()

    def see(
        self,
        at: float,
        screen: UiScreen,
        shown: UnitPanel | None = None,
        detail: UnitDetailReading | None = None,
    ) -> object:
        reading = MapReading({}, frozenset(), (), {}, {}, shown, None) if shown else None
        sensed = Sensed(StillWindow(at - 0.5, at, int(at * 10)), screen, map=reading, detail=detail)
        self.history = (*self.history, sensed)
        self.visit.observe(sensed)
        return self.visit.next(
            Belief(
                UiState(screen),
                UiBasis(UiSource.SEEN, sensed.still.frame_seq),
                FakeDomain(),
                history=self.history,
            )
        )


def name(action: object) -> str:
    assert isinstance(action, UiAction), action
    return action.operation.name


def test_with_a_whole_panel_the_visit_presses_it() -> None:
    run = Run()

    assert name(run.see(2.0, MENU, panel())) == PANEL_TAP
    assert run.visit.panel is not None and run.visit.panel.mech.icon is PanelIcon.RED


def test_the_visit_waits_for_a_whole_panel_and_keeps_it() -> None:
    run = Run()

    assert isinstance(run.see(2.0, MENU, panel(icon=None)), Wait)
    assert name(run.see(3.0, MENU, panel())) == PANEL_TAP
    run.see(4.0, MENU, panel(icon=None))

    assert run.visit.panel is not None and run.visit.panel.mech.icon is PanelIcon.RED


def test_without_a_whole_panel_the_visit_presses_after_the_wait() -> None:
    run = Run()

    run.see(2.0, MENU, panel(icon=None))

    assert name(run.see(2.0 + MenuVisit.PANEL_WAIT + 1.0, MENU, panel(icon=None))) == PANEL_TAP
    assert run.visit.panel is not None and run.visit.panel.mech.icon is None


def test_the_pages_go_to_the_unit_visit_until_it_is_done() -> None:
    run = Run()
    run.see(2.0, MENU, panel())
    page = UnitDetailReading(None, None, None, None, None)

    run.see(3.0, SUMMARY, detail=page)

    assert run.visit.unit.opened
    assert run.visit.unit.details() == (page,)


def test_after_the_pages_the_visit_goes_back_from_the_menu_and_is_done() -> None:
    run = Run()
    run.see(2.0, MENU, panel())
    run.see(3.0, SUMMARY, detail=UnitDetailReading(None, None, None, None, None))

    assert name(run.see(4.0, MENU, panel())) == "select_action_in_battle__back"
    assert run.see(5.0, OVERVIEW) == MenuVisitDone()


def test_the_menu_takes_at_most_two_presses_then_only_the_way_back() -> None:
    run = Run()
    steps = [run.see(at, MENU, panel()) for at in (2.0, 30.0, 60.0)]

    assert [name(step) for step in steps] == [
        PANEL_TAP,
        PANEL_TAP,
        "select_action_in_battle__back",
    ]
    assert run.see(90.0, OVERVIEW) == MenuVisitDone()
    assert not run.visit.unit.opened


def test_a_first_tap_that_opens_nothing_misses_after_the_deadline() -> None:
    run = Run()

    assert isinstance(run.see(4.0, OVERVIEW), Wait)
    assert run.see(6.0, OVERVIEW) == VisitMissed()
