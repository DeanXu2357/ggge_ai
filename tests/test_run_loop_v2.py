from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np
import pytest

from ggge_ai_2.actuator.contract import Dispatch, Gesture, Rect
from ggge_ai_2.agent.clock import now
from ggge_ai_2.agent.loop import RunResult
from ggge_ai_2.belief.contract import Belief
from ggge_ai_2.interpreter.contract import AutoMode, Screen, Situation
from ggge_ai_2.planner.map_moves import Wait
from ggge_ai_2.planner.map_sync import MapSync, MapSyncAction
from ggge_ai_2.stream.contract import Frame, Observation
from scripts.run_loop_v2 import parse_args, play_stage
from tests.ggge_ai_2.unit.agent.test_stage_entry import (
    BATTLE_SIM,
    STAGE,
    MockStageStore,
    board,
    survey,
    surveyed_plan,
)


def test_the_run_takes_a_stage_to_clear_or_a_stage_to_survey() -> None:
    clear = parse_args(["--stage", "story-1-1-hard"])
    survey_stage = parse_args(["--survey-stage", "story-1-1-hard"])

    assert (clear.stage, clear.survey_stage) == ("story-1-1-hard", None)
    assert (survey_stage.stage, survey_stage.survey_stage) == (None, "story-1-1-hard")


@pytest.mark.parametrize("argv", [[], ["--stage", STAGE, "--survey-stage", STAGE]])
def test_the_run_needs_exactly_one_of_the_two_stages(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        parse_args(argv)

    assert stopped.value.code == 2


@pytest.mark.parametrize("option", ["--stage", "--survey-stage"])
@pytest.mark.parametrize("stage", ["uc-hard-1", "story-1-1", "story-999-1-hard", ""])
def test_a_stage_id_of_another_form_is_an_error(
    option: str, stage: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        parse_args([option, stage])

    assert stopped.value.code == 2
    assert f"argument {option}: {stage!r} is not a stage id" in capsys.readouterr().err


@dataclass
class FakeGame:
    """A phone that shows the next screen after each gesture."""

    screens: list[Screen]
    stop: Event
    sent: list[Gesture] = field(default_factory=list[Gesture])
    seq: int = 100

    def latest(self) -> Frame:
        self.seq += 1
        assert self.seq < 200, "the run does not end"
        return Frame(np.zeros((1, 1, 3), np.uint8), now(), self.seq)

    def settled(self, after: float, deadline: float) -> Observation:
        raise AssertionError("the loop does not call it")

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        screen = self.screens[0]
        auto = AutoMode.MANUAL if screen is Screen.PLAYER_PHASE_OVERVIEW else None
        return Situation(frame.seq, screen, auto)

    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        self.sent.append(gesture)
        if len(self.screens) == 1:
            self.stop.set()
        else:
            self.screens.pop(0)
        return Dispatch(now(), now())


class SurveyOfOneStep:
    """The finished survey 'inner', which ends only after its first step here."""

    def __init__(self, inner: MapSync) -> None:
        self.inner = inner
        self.stepped = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def finished(self) -> bool:
        return self.stepped

    def can_continue(self, belief: Belief) -> bool:
        return True

    def decide(self, belief: Belief) -> MapSyncAction:
        self.stepped = True
        return Wait()


OVERVIEW, REWARD, LIST = (
    Screen.PLAYER_PHASE_OVERVIEW,
    Screen.DROP_REWARD_RESULT,
    Screen.STORY_STAGE_LIST,
)


@pytest.mark.parametrize(
    ("survey_stage", "screens", "result", "gestures", "last"),
    [
        (True, [OVERVIEW, REWARD, LIST], RunResult.DONE, 0, OVERVIEW),
        (False, [OVERVIEW, REWARD, LIST], RunResult.DONE, 2, LIST),
        (False, [OVERVIEW, REWARD], RunResult.STOPPED, 2, REWARD),
        (False, [OVERVIEW], RunResult.STOPPED, 1, OVERVIEW),
    ],
    ids=["survey_stage", "stage", "stage_stopped_on_the_way_back", "stage_stopped_in_battle"],
)
def test_both_options_survey_the_stage_and_only_stage_plays_it(
    tmp_path: Path,
    survey_stage: bool,
    screens: list[Screen],
    result: RunResult,
    gestures: int,
    last: Screen,
) -> None:
    store = MockStageStore()
    setup = replace(
        survey(store, board()), auto_checked=True, run_dir=tmp_path, survey_stage=survey_stage
    )
    finished, _ = surveyed_plan(setup)
    assert finished.survey is not None
    planner = SurveyOfOneStep(finished.survey.planner)
    setup = replace(setup, map_sync=lambda *_: planner)
    stop = Event()
    game = FakeGame(list(screens), stop)

    assert play_stage(game, game, game, game, BATTLE_SIM, setup, stop) is result

    assert len(store.stored) == 1
    assert (tmp_path / "survey_result.json").is_file()
    assert (len(game.sent), game.screens[0]) == (gestures, last)
