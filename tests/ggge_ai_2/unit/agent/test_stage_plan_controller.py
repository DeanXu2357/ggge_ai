from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ggge_ai_2.agent.belief import Belief, Passing, ScreenLock, UiBasis, UiSource
from ggge_ai_2.agent.contract import Evidence
from ggge_ai_2.agent.generic_plans import AutoOffPhase, AutoOffPlan, TapToContinuePlan
from ggge_ai_2.agent.stage_plan_controller import GREEDY_BUTTONS, StagePlan, StagePlanController
from ggge_ai_2.agent.ui_steps import any_operation
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisearch.contract import UiMove
from ggge_ai_2.uisim.contract import UiAutoMode, UiScreen, UiState
from ggge_ai_2.uisim.stage_sim import StageUiSim
from ggge_ai_2.uisim.stages import load_stages
from tests.ggge_ai_2.fakes.domain import FakeDomain

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
BATTLE_SIM = StageUiSim(load_stages(REAL_STAGES))
SEARCH = BfsUiSearch(BATTLE_SIM)
SCREEN = (2340, 1080)
NO_READINGS = Evidence(())
GOAL = UiScreen.DROP_REWARD_RESULT
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
WEAPON = UiScreen.SELECT_WEAPON_IN_BATTLE
FULL, SEMI, MANUAL = UiAutoMode.FULL, UiAutoMode.SEMI, UiAutoMode.MANUAL


def on(screen: UiScreen, auto: UiAutoMode | None = MANUAL, until: float = 10.0) -> Belief:
    return Belief(
        UiState(screen, auto=auto),
        UiBasis(UiSource.SEEN, 1),
        FakeDomain(),
        StillWindow(until - 0.5, until, 1),
    )


def untouched() -> AutoOffPlan:
    return AutoOffPlan(BATTLE_SIM, SCREEN)


def pending(at: float = 10.0) -> AutoOffPlan:
    plan = untouched()
    plan.next(on(OVERVIEW, auto=FULL, until=at), NO_READINGS)
    return plan


def confirmed(at: float = 10.0) -> AutoOffPlan:
    return pending(at).confirmed(on(OVERVIEW, auto=MANUAL, until=at + 1.0))


def plan(fallback: bool = False, auto: AutoOffPlan | None = None) -> StagePlan:
    return StagePlan(
        GOAL, BATTLE_SIM, SEARCH, SCREEN, auto or untouched(), TapToContinuePlan(SCREEN), fallback
    )


def stage(goal: UiScreen = GOAL) -> StagePlanController:
    return StagePlanController(goal, BATTLE_SIM, SEARCH, SCREEN)


@pytest.mark.parametrize(("screen", "name"), GREEDY_BUTTONS.items())
def test_greedy_part_takes_the_table_operation(screen: UiScreen, name: str):
    assert plan().still_valid(on(screen), NO_READINGS)
    assert plan().next(on(screen), NO_READINGS).name == name


def test_greedy_part_follows_the_table_where_the_screen_has_no_auto_toggle():
    assert plan().next(on(UiScreen.BATTLE_MAIN_SETTING, auto=FULL), NO_READINGS).name == (
        "battle_main_setting__close"
    )


def test_fallback_waits_on_the_weapon_screen():
    assert plan(fallback=True).still_valid(on(WEAPON), NO_READINGS)
    assert plan(fallback=True).next(on(WEAPON), NO_READINGS).name == "select_weapon_in_battle__wait"


def test_fallback_is_invalid_off_the_weapon_screen():
    assert not plan(fallback=True).still_valid(on(OVERVIEW), NO_READINGS)


@pytest.mark.parametrize("mode", [FULL, SEMI])
def test_battle_screen_outside_manual_gives_the_toggle_and_not_the_greedy_step(
    mode: UiAutoMode,
):
    step = plan().next(on(OVERVIEW, auto=mode), NO_READINGS)

    assert step.name == "player_phase_overview__auto"
    assert step.expected == ()


def test_lock_frame_comes_before_the_auto_toggle():
    locked = replace(on(OVERVIEW, auto=FULL), screen_lock=ScreenLock.ICON)

    assert plan().next(locked, NO_READINGS).name == "power_save_unlock"


def test_passing_frames_come_before_the_auto_toggle():
    wait = replace(on(OVERVIEW, auto=FULL), passing=Passing.WAIT)
    tap = replace(on(OVERVIEW, auto=FULL), passing=Passing.TAP_TO_CONTINUE)

    assert plan().next(wait, NO_READINGS).name == "passing_wait"
    assert plan().next(tap, NO_READINGS).name == "tap_to_continue"


def test_other_screen_gives_the_first_move_to_the_goal():
    belief = on(UiScreen.STORY_STAGE_LIST, auto=None)
    move = SEARCH.first_move(belief.ui, (), GOAL, any_operation)
    assert isinstance(move, UiMove)

    assert plan().still_valid(belief, NO_READINGS)
    assert plan().next(belief, NO_READINGS).name == move.operation.name


def test_plan_is_invalid_on_the_auto_confirmation():
    waiting = plan(auto=pending(10.0))

    assert not waiting.still_valid(on(OVERVIEW, auto=MANUAL), NO_READINGS)
    assert waiting.still_valid(on(OVERVIEW, auto=SEMI), NO_READINGS)


def test_stage_goal_is_reached_on_a_seen_goal_screen():
    assert stage().goal_reached(on(GOAL))


def test_stage_goal_is_not_reached_on_an_assumed_goal_screen():
    assumed = replace(on(GOAL), ui_basis=UiBasis(UiSource.ASSUMED))

    assert not stage().goal_reached(assumed)


def test_stage_goal_is_not_reached_on_a_passing_frame():
    assert not stage().goal_reached(replace(on(GOAL), passing=Passing.WAIT))


def test_stage_goal_is_not_reached_on_another_screen():
    assert not stage().goal_reached(on(UiScreen.STORY_STAGE_LIST))


def test_stage_think_without_history_gives_an_untouched_auto_plan():
    assert stage().think(on(WEAPON), NO_READINGS, []) == plan()


def test_stage_think_carries_the_auto_plan_from_history_and_confirms_it():
    previous = plan(auto=pending(10.0))

    thought = stage().think(on(OVERVIEW, auto=MANUAL, until=11.0), NO_READINGS, [previous])

    assert thought is not None
    assert thought.auto_off.phase() is AutoOffPhase.CONFIRMED
    assert thought.auto_off == confirmed(10.0)
    assert previous.auto_off.phase() is AutoOffPhase.PENDING


def test_stage_battle_that_starts_full_is_confirmed_only_after_manual():
    controller = stage()
    live = controller.think(on(OVERVIEW, auto=FULL, until=10.0), NO_READINGS, [])
    assert live is not None

    assert (
        live.next(on(OVERVIEW, auto=FULL, until=10.0), NO_READINGS).name
        == "player_phase_overview__auto"
    )
    semi = on(OVERVIEW, auto=SEMI, until=11.0)
    assert live.still_valid(semi, NO_READINGS)
    rethought = controller.think(semi, NO_READINGS, [controller.review(live, semi)])
    assert rethought is not None and rethought.auto_off.phase() is AutoOffPhase.PENDING
    assert live.next(semi, NO_READINGS).name == "player_phase_overview__auto"

    manual = on(OVERVIEW, auto=MANUAL, until=12.0)
    assert not live.still_valid(manual, NO_READINGS)
    thought = controller.think(manual, NO_READINGS, [controller.review(live, manual)])
    assert thought is not None and thought.auto_off.phase() is AutoOffPhase.CONFIRMED


def test_stage_review_stores_a_copy_of_the_auto_plan():
    live = plan()
    reviewed = stage().review(live, on(OVERVIEW, auto=FULL))

    live.next(on(OVERVIEW, auto=FULL), NO_READINGS)

    assert isinstance(reviewed, StagePlan)
    assert live.auto_off.phase() is AutoOffPhase.PENDING
    assert reviewed.auto_off.phase() is AutoOffPhase.UNTOUCHED


def test_stage_weapon_screen_after_a_valid_greedy_plan_gets_the_fallback():
    assert stage().think(on(WEAPON), NO_READINGS, [plan()]) == plan(fallback=True)


def test_stage_weapon_screen_after_the_auto_confirmation_gets_no_fallback():
    previous = plan(auto=pending(10.0))

    thought = stage().think(on(WEAPON, auto=MANUAL), NO_READINGS, [previous])

    assert thought == plan(auto=confirmed(10.0))


def test_stage_weapon_screen_after_the_fallback_gets_the_greedy_plan():
    assert stage().think(on(WEAPON), NO_READINGS, [plan(fallback=True)]) == plan()


def test_stage_think_gives_none_when_no_part_is_valid():
    goal = UiScreen.STORY_STAGE_LIST

    assert stage(goal).think(on(goal, auto=None), NO_READINGS, []) is None


def test_stage_think_keeps_a_valid_generic_plan_on_the_goal_screen():
    goal = UiScreen.STORY_STAGE_LIST
    frame = replace(on(goal, auto=None), passing=Passing.WAIT)

    assert stage(goal).think(frame, NO_READINGS, []) is not None
