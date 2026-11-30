from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.belief.contract import (
    Belief,
    FactionLabel,
    Sensed,
    Terrain,
    TerrainAdaptability,
    UiBasis,
    UiSource,
    UnitDetailReading,
)
from ggge_ai_2.planner.map_moves import UiAction, Wait
from ggge_ai_2.planner.summary_visit import SummaryVisit, VisitDone, VisitMissed
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiScreen, UiState
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
SEARCH = BfsUiSearch(ChartUiSim(load_chart(STAGES)))
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
MENU = UiScreen.SELECT_ACTION_IN_BATTLE
SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
TAB = UiScreen.UNIT_DETAIL_ACTION
PANEL_TAP = "select_action_in_battle__ally_panel_tap"


def page(
    current: Terrain | None = Terrain.SPACE, label: FactionLabel | None = FactionLabel.PLAYER
) -> UnitDetailReading:
    panel = TerrainAdaptability({terrain: 3 for terrain in Terrain}, current)
    return UnitDetailReading(
        None, None, None, None, None, terrain_adaptability=panel, faction_label=label
    )


def belief(*seen: tuple[float, UiScreen, UnitDetailReading | None]) -> Belief:
    history = tuple(
        Sensed(StillWindow(at - 0.5, at, int(at * 10)), screen, detail=detail)
        for at, screen, detail in seen
    )
    return Belief(
        UiState(seen[-1][1]),
        UiBasis(UiSource.SEEN, history[-1].still.frame_seq),
        FakeDomain(),
        history=history,
    )


def visit() -> SummaryVisit:
    return SummaryVisit((2, 3), SEARCH, start=10, deadline=5.0)


def name(action: object) -> str:
    assert isinstance(action, UiAction), action
    return action.operation.name


START = (1.0, OVERVIEW, None)
IN_MENU = (2.0, MENU, None)


def test_a_visit_from_the_menu_reads_the_summary_and_goes_back_to_the_overview() -> None:
    run = visit()
    whole = page()

    assert isinstance(run.next(belief(START)), Wait)
    assert name(run.next(belief(START, IN_MENU))) == PANEL_TAP
    opened = (START, IN_MENU, (3.0, SUMMARY, whole))
    assert name(run.next(belief(*opened))) == "unit_detail_summary__close"
    closed = (*opened, (4.0, MENU, None))
    assert name(run.next(belief(*closed))) == "select_action_in_battle__back"
    assert run.next(belief(*closed, (5.0, OVERVIEW, None))) == VisitDone(whole)


def test_a_page_that_opens_on_a_tab_goes_to_the_summary_first() -> None:
    run = visit()
    run.next(belief(START, IN_MENU))

    action = run.next(belief(START, IN_MENU, (3.0, TAB, None)))

    assert name(action) == "unit_detail_action__basic_info"


def test_a_first_tap_that_opens_nothing_misses_after_the_deadline() -> None:
    run = visit()

    assert isinstance(run.next(belief(START, (4.0, OVERVIEW, None))), Wait)
    assert run.next(belief(START, (6.0, OVERVIEW, None))) == VisitMissed()


def test_the_menu_takes_at_most_two_presses_then_only_the_way_back() -> None:
    run = visit()
    seen = [START, IN_MENU]
    names = [name(run.next(belief(*seen)))]
    for at in (30.0, 60.0):
        seen.append((at, MENU, None))
        names.append(name(run.next(belief(*seen))))

    assert names == [PANEL_TAP, PANEL_TAP, "select_action_in_battle__back"]
    seen.append((61.0, OVERVIEW, None))
    assert run.next(belief(*seen)) == VisitDone(None)


def test_the_menu_waits_for_the_press_until_its_deadline() -> None:
    run = visit()
    run.next(belief(START, IN_MENU))

    assert isinstance(run.next(belief(START, IN_MENU, (3.0, MENU, None))), Wait)


@pytest.mark.parametrize(
    "part", [page(current=None), page(label=None)], ids=["no_current", "no_label"]
)
def test_a_part_reading_waits_then_leaves_with_what_it_has(part: UnitDetailReading) -> None:
    run = visit()
    run.next(belief(START, IN_MENU))
    opened = (START, IN_MENU, (3.0, SUMMARY, part))

    assert isinstance(run.next(belief(*opened)), Wait)
    late = (*opened, (7.0, SUMMARY, part))
    assert name(run.next(belief(*late))) == "unit_detail_summary__close"
    done = (*late, (8.0, MENU, None), (9.0, OVERVIEW, None))
    run.next(belief(*done[:-1]))
    assert run.next(belief(*done)) == VisitDone(part)


def test_a_visit_from_the_overview_panel_closes_back_to_the_overview() -> None:
    run = visit()
    whole = page(label=FactionLabel.ENEMY)
    opened = (START, (2.0, SUMMARY, whole))

    assert name(run.next(belief(*opened))) == "unit_detail_summary__close"
    assert run.next(belief(*opened, (3.0, OVERVIEW, None))) == VisitDone(whole)
