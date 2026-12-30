"""A survey that finds itself outside its stage goes back into the stage and starts again."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ggge_ai_2.agent.contract import UnreachableGoal
from ggge_ai_2.agent.return_to_stage_plan import LEAVE_BUTTONS, RETURN_BUTTONS
from ggge_ai_2.agent.stage_plan_controller import MAX_RETURNS, StageEntry, StagePlan
from ggge_ai_2.belief.contract import Belief
from ggge_ai_2.screenmodel.scroll_order import Difficulty, Series, Stage
from ggge_ai_2.uisim.contract import UiAutoMode, UiScreen
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.stage_lists import StageLists
from tests.ggge_ai_2.unit.agent.test_stage_entry import (
    MockStageStore,
    REAL_STAGES,
    board,
    controller,
    stage_plan,
    survey,
)

SETUP = survey(MockStageStore(), board())
CONTROLLER = controller(SETUP)
PREVIEW = UiScreen.BATTLE_INFO_PREVIEW


def start(game: StageLists) -> StagePlan:
    """Return the first plan of a run."""
    plan = CONTROLLER.think(game.sense(), [])
    assert plan is not None
    return plan


def run(game: StageLists, plan: StagePlan, limit: int = 300) -> tuple[StagePlan, Belief]:
    """Drive the plan as the main loop does, until the battle info preview shows."""
    for _ in range(limit):
        belief = game.sense()
        if game.screen is PREVIEW:
            return plan, belief
        if not plan.still_valid(belief):
            following = CONTROLLER.think(belief, [CONTROLLER.review(plan, belief)])
            assert following is not None, "the controller gave up"
            plan = following
        game.do(plan.next(belief))
    raise AssertionError(f"no end: {game.log[-12:]}")


def test_a_survey_that_sees_the_hall_returns_to_the_same_stage():
    game = StageLists(screen=UiScreen.HALL_PAGE)
    surveying = stage_plan(StageEntry.PASSED, SETUP, surveying=True)

    plan, belief = run(game, surveying)

    assert game.series is Series.GUNDAM
    assert game.selected == Stage(Difficulty.HARD, 1)
    assert game.log.count("sortie") == 1
    assert plan.survey is None
    assert plan.returns == 1

    game.auto = UiAutoMode.MANUAL
    belief = game.sense()
    checked = CONTROLLER.think(belief, [plan])
    assert checked is not None and checked.entry is StageEntry.SURVEY_CHECK

    game.screen = UiScreen.PLAYER_PHASE_OVERVIEW
    again = CONTROLLER.think(game.sense(), [checked])
    assert again is not None and again.survey is not None
    assert surveying.survey is not None
    assert again.survey.planner is not surveying.survey.planner
    assert again.returns == 1


def test_a_battle_that_the_game_offers_to_resume_is_resumed():
    game = StageLists(screen=UiScreen.RESUME_BATTLE_CHECK)

    run(game, stage_plan(StageEntry.PASSED, SETUP, surveying=True))

    assert game.log == ["sortie_again"]


def test_a_download_after_the_sortie_goes_on():
    game = StageLists(screen=UiScreen.HALL_PAGE, download_first=True)

    run(game, stage_plan(StageEntry.PASSED, SETUP, surveying=True))

    assert game.log[-2:] == ["sortie", "download"]


def test_a_formation_with_an_empty_place_still_sorties():
    game = StageLists(screen=UiScreen.HALL_PAGE, vacancy=True, download_first=True)

    run(game, stage_plan(StageEntry.PASSED, SETUP, surveying=True))

    assert game.log[-3:] == ["sortie", "sortie", "download"]


@pytest.mark.parametrize(
    "screen",
    [
        UiScreen.PLAYER_PHASE_OVERVIEW,
        UiScreen.BATTLE_MAIN_SETTING,
        UiScreen.GIVE_UP_BATTLE_CHECK,
    ],
)
def test_a_run_that_starts_in_a_battle_gives_it_up_and_enters_the_stage(screen: UiScreen):
    game = StageLists(screen=screen, auto=UiAutoMode.MANUAL)

    plan, belief = run(game, start(game))

    assert game.log.count("give_up") >= 1
    assert game.series is Series.GUNDAM
    assert game.selected == Stage(Difficulty.HARD, 1)
    assert game.log.count("sortie") == 1
    checked = CONTROLLER.think(belief, [plan])
    assert checked is not None and checked.entry is StageEntry.SURVEY_CHECK


def test_a_run_that_starts_on_the_preview_of_a_battle_leaves_it():
    game = StageLists(screen=PREVIEW, auto=UiAutoMode.MANUAL)

    game.do(start(game).next(game.belief))

    assert game.screen is UiScreen.PLAYER_PHASE_OVERVIEW


def test_a_run_does_not_resume_the_battle_of_an_earlier_run():
    game = StageLists(screen=UiScreen.RESUME_BATTLE_CHECK)

    run(game, start(game))

    assert game.log[0] == "leave"


def test_a_run_that_starts_on_the_vacancy_check_does_not_sortie_there():
    game = StageLists(screen=UiScreen.UNIT_VACANCY_CHECK)

    run(game, start(game))

    assert game.log[0] == "cancel"
    assert game.series is Series.GUNDAM


@pytest.mark.parametrize("screen", [UiScreen.SELECT_ACTION_IN_BATTLE, UiScreen.UNIT_DETAIL_SUMMARY])
def test_a_menu_of_the_battle_keeps_the_survey(screen: UiScreen):
    plan = stage_plan(StageEntry.PASSED, SETUP, surveying=True)

    assert plan.still_valid(StageLists(screen=screen).sense())


def test_the_plan_never_presses_the_sortie_a_second_time():
    game = StageLists(screen=UiScreen.HALL_PAGE, dead_sortie=True)

    with pytest.raises(UnreachableGoal):
        run(game, stage_plan(StageEntry.PASSED, SETUP, surveying=True))

    assert game.log.count("sortie") == 1


@pytest.mark.parametrize(
    "screen", [UiScreen.AP_RECOVERY_OVERLAY, UiScreen.BATTLE_PREP_RESPONSE_ATTACK]
)
def test_a_screen_whose_way_out_costs_something_stops_the_run(screen: UiScreen):
    with pytest.raises(UnreachableGoal):
        run(StageLists(screen=screen), stage_plan(StageEntry.PASSED, SETUP, surveying=True))


def test_too_many_returns_stop_the_run():
    plan = replace(stage_plan(StageEntry.PASSED, SETUP, surveying=True), returns=MAX_RETURNS)

    assert CONTROLLER.think(StageLists(screen=UiScreen.HALL_PAGE).sense(), [plan]) is None


def test_a_stage_id_without_a_place_in_the_lists_stops_the_run():
    setup = replace(SETUP, stage="event-1")
    plan = stage_plan(StageEntry.PASSED, setup, surveying=True)
    hall = StageLists(screen=UiScreen.HALL_PAGE).sense()

    assert controller(setup).think(hall, [plan]) is None


def test_each_button_of_the_return_exists():
    chart = load_chart(Path(REAL_STAGES))
    buttons = {t.button for screen in chart.screens.values() for t in screen.transitions}

    assert RETURN_BUTTONS | LEAVE_BUTTONS <= buttons
