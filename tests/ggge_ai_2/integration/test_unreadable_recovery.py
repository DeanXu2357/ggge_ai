from __future__ import annotations

import logging
from dataclasses import dataclass, field
from threading import Event

import numpy as np
import pytest

from ggge_ai_2.actuator.contract import Dispatch, Gesture, Rect, Tap
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.agent.loop import Agent, RunResult
from ggge_ai_2.agent.traced import TracedPlanController
from ggge_ai_2.agent.unreadable_recovery import (
    PASSING_STALL_TIMEOUT,
    SAFE_TAP_RATIO,
    UNREADABLE_WAIT,
    HandleUnreadablePlan,
    HandleUnreadablePlanController,
)
from ggge_ai_2.belief.contract import Belief, UiBasis, UiSource
from ggge_ai_2.interpreter.contract import Screen, Situation
from ggge_ai_2.stream.contract import Frame, Observation
from ggge_ai_2.uisim.contract import UiScreen, UiState
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.fakes.uisim import FakeUiSim
from tests.ggge_ai_2.spans import named, recorded_spans

SCREEN = (234, 108)
SAFE_TAP = Tap((round(SCREEN[0] * SAFE_TAP_RATIO[0]), round(SCREEN[1] * SAFE_TAP_RATIO[1])))
LIST = UiState(UiScreen.STORY_STAGE_LIST)
INFO = UiState(UiScreen.SORTIE_PREP)
DEADLINE = 3.0
DISPATCHED = Dispatch(10.0, 10.1)


def logged(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == message]


def frame(seq: int, at: float) -> Frame:
    return Frame(np.zeros((SCREEN[1], SCREEN[0], 3), np.uint8), at, seq)


def still(seq: int, at: float) -> list[Frame]:
    return [frame(seq, at - 0.5), frame(seq, at)]


def expected(ui: UiState) -> Belief:
    return Belief(ui, UiBasis(UiSource.ASSUMED), FakeDomain())


def open_info_step() -> Step:
    return Step("open_info", Tap((100, 50)), (), DEADLINE, (expected(INFO),))


@dataclass
class FakeStream:
    frames: list[Frame]

    def latest(self) -> Frame:
        return self.frames.pop(0)

    def settled(self, after: float, deadline: float) -> Observation:
        raise AssertionError("the loop settles on the interpretation, not on pixel stillness")


@dataclass
class FakeActuator:
    sent: list[tuple[Gesture, tuple[Rect, ...]]] = field(default_factory=list)

    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        self.sent.append((gesture, band))
        return DISPATCHED


@dataclass
class FakeInterpreter:
    shows: dict[int, Screen]
    asked: list[int] = field(default_factory=list[int])

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        self.asked.append(frame.seq)
        screen = self.shows.get(frame.seq)
        return None if screen is None else Situation(frame.seq, screen)


@dataclass
class ScriptedPlan:
    steps: list[Step]

    def still_valid(self, belief: Belief) -> bool:
        return True

    def next(self, belief: Belief) -> Step:
        return self.steps.pop(0)


@dataclass
class ScriptedController:
    plans: list[ScriptedPlan | None]
    goals: list[bool]
    checked: list[Belief] = field(default_factory=list[Belief])

    def goal_reached(self, belief: Belief) -> bool:
        self.checked.append(belief)
        return self.goals.pop(0)

    def think(self, belief: Belief, history: object) -> ScriptedPlan | None:
        return self.plans.pop(0)

    def review(self, plan: ScriptedPlan, belief: Belief) -> object:
        return plan


def make_agent(
    stream: FakeStream,
    local_shows: dict[int, Screen],
    fallback_shows: dict[int, Screen],
    inner: ScriptedController,
    actuator: FakeActuator | None = None,
) -> tuple[Agent[HandleUnreadablePlan[ScriptedPlan]], FakeInterpreter, FakeActuator]:
    sent = actuator or FakeActuator()
    fallback = FakeInterpreter(fallback_shows)
    controller = HandleUnreadablePlanController(inner, SCREEN)
    agent = Agent(
        stream=stream,
        actuator=sent,
        interpreter=FakeInterpreter(local_shows),
        fallback=fallback,
        uisim=FakeUiSim(),
        plan_controller=controller,
        belief=Belief(LIST, UiBasis(UiSource.ASSUMED), FakeDomain()),
        stop=Event(),
    )
    return agent, fallback, sent


def test_startup_on_llm_only_screen_uses_llm_once_per_screen_and_keeps_prediction(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    inner = ScriptedController(
        [ScriptedPlan([open_info_step(), open_info_step()])], goals=[False, False, True]
    )
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0)])
    fallback_shows = {
        1: Screen.STORY_STAGE_LIST,
        2: Screen.SORTIE_PREP,
        3: Screen.SORTIE_PREP,
    }

    agent, fallback, actuator = make_agent(stream, {}, fallback_shows, inner)

    assert agent.run() is RunResult.DONE
    assert fallback.asked == [1, 2, 3]
    assert actuator.sent == [(Tap((100, 50)), ()), (Tap((100, 50)), ())]
    [compared] = logged(caplog, "matches")
    assert compared.__dict__["frame_seq"] == 2
    assert compared.__dict__["same"]
    assert compared.__dict__["in_time"]


def test_battle_transition_after_local_rule_waits_and_recovers_without_llm_or_tap(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 0.0)
    inner = ScriptedController([ScriptedPlan([open_info_step()])], goals=[False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 11.0 + UNREADABLE_WAIT - 0.1)])
    local_shows = {1: Screen.PLAYER_PHASE_OVERVIEW, 3: Screen.PLAYER_PHASE_OVERVIEW}

    agent, fallback, actuator = make_agent(stream, local_shows, {}, inner)

    assert agent.run() is RunResult.DONE
    assert fallback.asked == []
    assert actuator.sent == [(Tap((100, 50)), ())]


def test_battle_transition_past_wait_taps_safe_point_and_recovers_without_llm(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 0.0)
    inner = ScriptedController([ScriptedPlan([open_info_step()])], goals=[False, True])
    stream = FakeStream(
        [*still(1, 1.0), *still(2, 11.0), *still(3, 11.0 + UNREADABLE_WAIT), *still(4, 18.0)]
    )
    local_shows = {1: Screen.PLAYER_PHASE_OVERVIEW, 4: Screen.PLAYER_PHASE_OVERVIEW}

    agent, fallback, actuator = make_agent(stream, local_shows, {}, inner)

    assert agent.run() is RunResult.DONE
    assert fallback.asked == []
    assert actuator.sent == [(Tap((100, 50)), ()), (SAFE_TAP, ())]


def test_battle_transition_persisting_after_tap_asks_llm_once_and_recognizes_screen(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 0.0)
    inner = ScriptedController([ScriptedPlan([open_info_step()])], goals=[False, True])
    stream = FakeStream(
        [*still(1, 1.0), *still(2, 11.0), *still(3, 11.0 + UNREADABLE_WAIT), *still(4, 18.0)]
    )
    local_shows = {1: Screen.PLAYER_PHASE_OVERVIEW}
    fallback_shows = {4: Screen.BATTLE_SCORE_RESULT}

    agent, fallback, actuator = make_agent(stream, local_shows, fallback_shows, inner)

    assert agent.run() is RunResult.DONE
    assert fallback.asked == [4]
    assert actuator.sent == [(Tap((100, 50)), ()), (SAFE_TAP, ())]
    assert inner.checked[-1].ui == UiState(UiScreen.BATTLE_SCORE_RESULT)


def test_battle_transition_persisting_after_tap_halts_when_llm_returns_none(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    caplog.set_level(logging.ERROR, logger="ggge_ai_2.agent.unreadable_recovery")
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 0.0)
    inner = ScriptedController([ScriptedPlan([open_info_step()])], goals=[False])
    stream = FakeStream(
        [*still(1, 1.0), *still(2, 11.0), *still(3, 11.0 + UNREADABLE_WAIT), *still(4, 18.0)]
    )
    local_shows = {1: Screen.PLAYER_PHASE_OVERVIEW}

    agent, fallback, actuator = make_agent(stream, local_shows, {}, inner)

    assert agent.run() is RunResult.HALTED
    assert fallback.asked == [4]
    assert actuator.sent == [(Tap((100, 50)), ()), (SAFE_TAP, ())]
    [record] = logged(caplog, "guard on an unreadable screen")
    assert record.__dict__["unreadable_since_frame_seq"] == 2


def test_persistent_loading_after_tap_does_not_re_tap_and_halts_at_stall_timeout(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    caplog.set_level(logging.ERROR, logger="ggge_ai_2.agent.unreadable_recovery")
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 0.0)
    wait_step = Step("wait_loading", None, (), 0.0, ())
    inner = ScriptedController(
        [ScriptedPlan([open_info_step(), wait_step])],
        goals=[False, False, False, False],
    )
    stream = FakeStream(
        [
            *still(1, 1.0),
            *still(2, 11.0),
            *still(3, 11.0 + UNREADABLE_WAIT),
            *still(4, 18.0),
            *still(5, 18.0 + PASSING_STALL_TIMEOUT),
        ]
    )
    local_shows = {1: Screen.PLAYER_PHASE_OVERVIEW}
    fallback_shows = {4: Screen.LOADING, 5: Screen.LOADING}

    agent, fallback, actuator = make_agent(stream, local_shows, fallback_shows, inner)

    assert agent.run() is RunResult.HALTED
    assert actuator.sent == [(Tap((100, 50)), ()), (SAFE_TAP, ())]
    assert fallback.asked == [4, 5]
    [record] = logged(caplog, "guard on a stalled passing screen")
    assert record.__dict__["stall_since_frame_seq"] == 4
    assert record.__dict__["frame_seq"] == 5


def test_traced_wrapper_records_identify_span_under_cycle():
    exporter = recorded_spans()
    inner = ScriptedController([], goals=[True])
    fallback = FakeInterpreter({1: Screen.STORY_STAGE_LIST})
    agent = Agent(
        stream=FakeStream(still(1, 1.0)),
        actuator=FakeActuator(),
        interpreter=FakeInterpreter({}),
        fallback=fallback,
        uisim=FakeUiSim(),
        plan_controller=TracedPlanController(HandleUnreadablePlanController(inner, SCREEN)),
        belief=Belief(LIST, UiBasis(UiSource.ASSUMED), FakeDomain()),
        stop=Event(),
    )

    assert agent.run() is RunResult.DONE
    assert fallback.asked == [1]
    cycles = {span.context.span_id: span for span in named(exporter, "cycle") if span.context}
    [identify] = named(exporter, "identify")
    assert identify.parent is not None and identify.parent.span_id in cycles
