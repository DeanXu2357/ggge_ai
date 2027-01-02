from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from opentelemetry.trace import NoOpTracer, StatusCode

from ggge_ai_2.actuator.contract import Dispatch, Gesture, GestureBlocked, Rect, Tap
from ggge_ai_2.agent.contract import Plan, Step, UnreachableGoal
from ggge_ai_2.agent.traced import TracedPlanController
from ggge_ai_2.agent.loop import (
    MISMATCH_LIMIT,
    TRANSITION_LIMIT,
    Agent,
    Predicted,
    RunResult,
)
from ggge_ai_2.agent.runlog import RunLog
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.belief.contract import (
    Belief,
    CameraView,
    CellReading,
    MapReading,
    Passing,
    ScreenLock,
    Sensed,
    UiBasis,
    UiSource,
    UnitDetailReading,
    screen_history,
)
from ggge_ai_2.belief.contract import Phase as BeliefPhase
from ggge_ai_2.belief.decisions import DecisionLog, DecisionRecord, TapEmptyIntent
from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.interpreter.contract import (
    AutoMode,
    Phase,
    Screen,
    SeenCameraView,
    SeenCell,
    SeenMap,
    SeenUnitDetail,
    Situation,
    TransitionFrame,
)
from ggge_ai_2.stream.contract import Frame, Observation, StillWindow
from ggge_ai_2.stream.files import FrameFiles
from ggge_ai_2.uisim.contract import (
    Operation,
    Outcome,
    RatioRect,
    UiAutoMode,
    UiScreen,
    UiState,
)
from ggge_ai_2.uisim.chart import Chart, Group, ScreenChart, Transition
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.fakes.uisim import FakeUiSim
from tests.ggge_ai_2.spans import named, recorded_spans

REAL_STAGES = Path(__file__).resolve().parents[3] / "assets" / "ui_stages" / "stages.json"
LIST = UiState(UiScreen.STORY_STAGE_LIST)
INFO = UiState(UiScreen.SORTIE_PREP)
DEADLINE = 3.0
BAND = (Rect(0, 0, 50, 50),)
TAP = Tap((100, 100))
DISPATCHED = Dispatch(10.0, 10.1)


def frame(seq: int, at: float, shade: int = 0) -> Frame:
    return Frame(np.full((1, 1, 3), shade, np.uint8), at, seq)


def window(seq: int, at: float) -> StillWindow:
    return StillWindow(at - 0.5, at, seq)


def still(seq: int, at: float) -> list[Frame]:
    return [frame(seq, at - 0.5), frame(seq, at)]


def expected(ui: UiState) -> Belief:
    return Belief(ui, UiBasis(UiSource.ASSUMED), FakeDomain())


def step(then: UiState = INFO, name: str = "open_info") -> Step:
    return Step(name, TAP, BAND, DEADLINE, (expected(then),))


@dataclass
class FakeStream:
    frames: list[Frame]

    def latest(self) -> Frame:
        return self.frames.pop(0)

    def settled(self, after: float, deadline: float) -> Observation:
        raise AssertionError("the loop settles on the interpretation, not on pixel stillness")


@dataclass
class FakeActuator:
    blocks: list[bool] = field(default_factory=list)
    sent: list[tuple[Gesture, tuple[Rect, ...]]] = field(default_factory=list)

    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        if self.blocks and self.blocks.pop(0):
            raise GestureBlocked
        self.sent.append((gesture, band))
        return DISPATCHED


@dataclass
class StoppingStream(FakeStream):
    stop: Event

    def latest(self) -> Frame:
        shot = super().latest()
        if not self.frames:
            self.stop.set()
        return shot


@dataclass
class FakeInterpreter:
    shows: dict[int, Screen]
    autos: dict[int, AutoMode] = field(default_factory=dict[int, AutoMode])
    maps: dict[int, SeenMap] = field(default_factory=dict[int, SeenMap])
    phases: dict[int, Phase] = field(default_factory=dict[int, Phase])
    turns: dict[int, int] = field(default_factory=dict[int, int])
    unit_details: dict[int, SeenUnitDetail] = field(default_factory=dict[int, SeenUnitDetail])

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        seq = frame.seq
        screen = self.shows.get(seq)
        if screen is None:
            return None
        return Situation(
            seq,
            screen,
            self.autos.get(seq),
            phase=self.phases.get(seq),
            turn=self.turns.get(seq),
            map=self.maps.get(seq),
            unit_detail=self.unit_details.get(seq),
        )


@dataclass
class MockInterpreter:
    shows: dict[int, Screen]
    asked: list[int] = field(default_factory=list[int])
    seen_candidates: list[frozenset[Screen]] = field(default_factory=list[frozenset[Screen]])

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        self.asked.append(frame.seq)
        self.seen_candidates.append(candidates)
        screen = self.shows.get(frame.seq)
        return None if screen is None else Situation(frame.seq, screen)


@dataclass
class ScriptedPlan:
    steps: list[Step]
    valid: list[bool] = field(default_factory=list)
    given: list[tuple[Sensed, ...]] = field(default_factory=list[tuple[Sensed, ...]])

    def still_valid(self, belief: Belief) -> bool:
        return self.valid.pop(0) if self.valid else True

    def next(self, belief: Belief) -> Step:
        self.given.append(belief.history)
        return self.steps.pop(0)


@dataclass
class ScriptedController:
    plans: list[ScriptedPlan | None]
    goals: list[bool]
    checked: list[Belief] = field(default_factory=list)
    thought: list[tuple[Belief, tuple[object, ...]]] = field(default_factory=list)
    given: list[tuple[Sensed, ...]] = field(default_factory=list[tuple[Sensed, ...]])
    reviewed: list[Plan] = field(default_factory=list)

    def goal_reached(self, belief: Belief) -> bool:
        self.checked.append(belief)
        return self.goals.pop(0)

    def think(self, belief: Belief, history: Sequence[object]) -> Plan | None:
        self.thought.append((belief, tuple(history)))
        self.given.append(belief.history)
        return self.plans.pop(0)

    def review(self, plan: Plan, belief: Belief) -> object:
        self.reviewed.append(plan)
        return plan


def start() -> Belief:
    return Belief(LIST, UiBasis(UiSource.ASSUMED), FakeDomain())


def make_agent(
    stream: FakeStream,
    shows: dict[int, Screen],
    controller: ScriptedController,
    actuator: FakeActuator | None = None,
    stop: Event | None = None,
    runlog: RunLog | None = None,
    interpreter: FakeInterpreter | None = None,
    fallback: FakeInterpreter | MockInterpreter | None = None,
) -> Agent:
    return Agent(
        stream=stream,
        actuator=actuator or FakeActuator(),
        interpreter=interpreter or FakeInterpreter(shows),
        fallback=fallback or FakeInterpreter({}),
        uisim=FakeUiSim(),
        plan_controller=controller,
        belief=start(),
        stop=stop or Event(),
        runlog=runlog,
    )


def logged(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == message]


def test_animated_screen_settles_on_two_frames_with_the_same_interpretation():
    stream = FakeStream([frame(1, 1.0, shade=0), frame(2, 1.4, shade=200)])
    controller = ScriptedController([], goals=[True])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.STORY_STAGE_LIST}

    assert make_agent(stream, shows, controller).run() is RunResult.DONE
    assert controller.checked[0].ui == LIST
    assert controller.checked[0].current_still == StillWindow(1.0, 1.4, 2)


SEEN = SeenMap(
    {ScreenCell((0, 0)): SeenCell.EMPTY},
    frozenset(),
    (),
    {},
    {},
    None,
    None,
    SeenCameraView((0.5, 0.5), 1.0, 1.0, 1.0),
    None,
)
READING = MapReading(
    {ScreenCell((0, 0)): CellReading.EMPTY},
    frozenset(),
    (),
    {},
    {},
    None,
    None,
    CameraView((0.5, 0.5), 1.0, 1.0, 1.0),
)


def test_every_map_of_a_situation_goes_into_the_history_with_its_phase_and_turn():
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = {1: Screen.PLAYER_PHASE_OVERVIEW, 2: Screen.PLAYER_PHASE_OVERVIEW}
    interpreter = FakeInterpreter(shows, maps={2: SEEN}, phases={2: Phase.PLAYER}, turns={2: 3})
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False, True])
    agent = make_agent(stream, shows, controller, interpreter=interpreter)

    assert agent.run() is RunResult.DONE
    assert [
        (record.still, record.map, record.phase, record.turn)
        for record in agent.belief.history
        if record.map is not None
    ] == [(window(2, 11.0), READING, BeliefPhase.PLAYER, 3)]


def readings(records: tuple[Sensed, ...]) -> list[tuple[StillWindow, MapReading | None]]:
    return [(record.still, record.map) for record in records if record.map is not None]


def test_the_plan_gets_the_history_up_to_this_cycle_in_the_belief():
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 21.0)])
    shows = dict.fromkeys(range(1, 4), Screen.PLAYER_PHASE_OVERVIEW)
    plan = ScriptedPlan([step(), step()])
    controller = ScriptedController([plan], goals=[False, False, True])
    interpreter = FakeInterpreter(shows, maps={2: SEEN})
    agent = make_agent(stream, shows, controller, interpreter=interpreter)

    assert agent.run() is RunResult.DONE
    assert [readings(records) for records in plan.given] == [[], [(window(2, 11.0), READING)]]


def test_think_gets_the_history_up_to_this_cycle_in_the_belief():
    plan = ScriptedPlan([step()], valid=[False])
    controller = ScriptedController([plan, None], goals=[False, False, False])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = {1: Screen.PLAYER_PHASE_OVERVIEW, 2: Screen.PLAYER_PHASE_OVERVIEW}
    interpreter = FakeInterpreter(shows, maps={2: SEEN})
    agent = make_agent(stream, shows, controller, interpreter=interpreter)

    assert agent.run() is RunResult.HALTED
    assert [readings(records) for records in controller.given] == [
        [],
        [(window(2, 11.0), READING)],
    ]


def test_the_plan_gets_the_unit_detail_readings_up_to_this_cycle_in_the_belief():
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 21.0)])
    shows = dict.fromkeys(range(1, 4), Screen.UNIT_DETAIL_STATE)
    plan = ScriptedPlan([step(), step()])
    controller = ScriptedController([plan], goals=[False, False, True])
    interpreter = FakeInterpreter(shows, unit_details={2: SeenUnitDetail(total_power=91016)})
    agent = make_agent(stream, shows, controller, interpreter=interpreter)

    assert agent.run() is RunResult.DONE
    assert [
        [(record.still, record.detail) for record in records if record.detail is not None]
        for records in plan.given
    ] == [[], [(window(2, 11.0), UnitDetailReading(91016, None, None, None, None))]]


def test_sense_does_not_ask_the_fallback_when_the_interpreter_recognizes_no_screen():
    stream = FakeStream([frame(1, 1.0), frame(2, 1.4)])
    fallback = MockInterpreter({1: Screen.SORTIE_PREP, 2: Screen.SORTIE_PREP})

    sensed = make_agent(stream, {}, ScriptedController([], goals=[]), fallback=fallback).sense()

    assert sensed is not None
    assert sensed.screen is None
    assert not sensed.fallback_checked
    assert fallback.asked == []


def test_sense_does_not_ask_the_fallback_when_the_interpreter_recognizes_the_screen():
    stream = FakeStream([frame(1, 1.0), frame(2, 1.4)])
    shows = {1: Screen.SORTIE_PREP, 2: Screen.SORTIE_PREP}
    fallback = MockInterpreter({})

    make_agent(stream, shows, ScriptedController([], goals=[]), fallback=fallback).sense()

    assert fallback.asked == []


def test_sense_settles_on_the_second_of_two_equal_interpretations(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    stream = FakeStream([frame(1, 1.0), frame(2, 1.4), frame(3, 1.8)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP, 3: Screen.SORTIE_PREP}

    sensed = make_agent(stream, shows, ScriptedController([], goals=[])).sense()

    assert sensed is not None
    assert sensed.still == StillWindow(1.4, 1.8, 3)
    assert sensed.screen is UiScreen.SORTIE_PREP
    [unsettled] = logged(caplog, "sense unsettled")
    assert unsettled.__dict__["frame_seq"] == 2
    assert unsettled.__dict__["first"] == (Screen.STORY_STAGE_LIST, None)
    assert unsettled.__dict__["second"] == (Screen.SORTIE_PREP, None)


@dataclass
class ReadingInterpreter(FakeInterpreter):
    read: list[int] = field(default_factory=list[int])

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        self.read.append(frame.seq)
        return super().interpret(frame, candidates)


def test_sense_skips_frames_before_the_first_delay():
    stream = FakeStream([frame(1, 10.1), frame(2, 10.5), frame(3, 11.2)])
    shows = dict.fromkeys(range(1, 4), Screen.SORTIE_PREP)
    interpreter = ReadingInterpreter(shows)
    agent = replace(
        make_agent(stream, shows, ScriptedController([], goals=[]), interpreter=interpreter),
        first_delay=0.4,
    )
    agent.act(step())

    sensed = agent.sense()

    assert sensed is not None
    assert sensed.still == StillWindow(10.5, 11.2, 3)
    assert interpreter.read == [2, 3]


@dataclass
class SwipeActuator(FakeActuator):
    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        super().dispatch(gesture, band)
        return Dispatch(10.0, 10.5)


def test_sense_counts_the_first_delay_from_the_end_of_the_gesture():
    stream = FakeStream([frame(1, 10.45), frame(2, 10.95), frame(3, 11.6)])
    shows = dict.fromkeys(range(1, 4), Screen.SORTIE_PREP)
    interpreter = ReadingInterpreter(shows)
    agent = replace(
        make_agent(
            stream,
            shows,
            ScriptedController([], goals=[]),
            actuator=SwipeActuator(),
            interpreter=interpreter,
        ),
        first_delay=0.4,
    )
    agent.act(step())

    sensed = agent.sense()

    assert sensed is not None
    assert interpreter.read == [2, 3]


def test_sense_spaces_the_two_frames_by_the_pair_gap():
    stream = FakeStream([frame(1, 1.0), frame(2, 1.2), frame(3, 1.7)])
    shows = dict.fromkeys(range(1, 4), Screen.SORTIE_PREP)
    interpreter = ReadingInterpreter(shows)
    agent = replace(
        make_agent(stream, shows, ScriptedController([], goals=[]), interpreter=interpreter),
        pair_gap=0.6,
    )

    sensed = agent.sense()

    assert sensed is not None
    assert sensed.still == StillWindow(1.0, 1.7, 3)
    assert interpreter.read == [1, 3]


@dataclass
class TransitionInterpreter(ReadingInterpreter):
    transitions: set[int] = field(default_factory=set[int])

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        situation = super().interpret(frame, candidates)
        if frame.seq in self.transitions:
            raise TransitionFrame(frame.seq)
        return situation


def test_sense_reads_a_new_frame_300_ms_after_a_transition_frame():
    stream = FakeStream([frame(1, 1.0), frame(2, 1.1), frame(3, 1.3), frame(4, 1.4)])
    shows = {3: Screen.SORTIE_PREP, 4: Screen.SORTIE_PREP}
    interpreter = TransitionInterpreter(shows, transitions={1})
    fallback = MockInterpreter({})
    agent = make_agent(
        stream,
        shows,
        ScriptedController([], goals=[]),
        interpreter=interpreter,
        fallback=fallback,
    )

    sensed = agent.sense()

    assert sensed is not None
    assert sensed.still == StillWindow(1.3, 1.4, 4)
    assert interpreter.read == [1, 3, 4]
    assert fallback.asked == []


def test_sense_pairs_no_transition_frame():
    stream = FakeStream([frame(1, 1.0), frame(2, 1.4), frame(3, 1.5), frame(4, 1.7)])
    shows = {1: Screen.SORTIE_PREP, 4: Screen.SORTIE_PREP}
    interpreter = TransitionInterpreter(shows, transitions={2})
    agent = make_agent(stream, shows, ScriptedController([], goals=[]), interpreter=interpreter)

    sensed = agent.sense()

    assert sensed is not None
    assert sensed.still == StillWindow(1.0, 1.7, 4)
    assert interpreter.read == [1, 2, 4]


def test_sense_gives_no_screen_after_the_limit_of_transition_frames(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    last = TRANSITION_LIMIT
    frames = [frame(seq, 1.0 + 0.5 * seq) for seq in range(1, last + 3)]
    shows = {last + 1: Screen.SORTIE_PREP, last + 2: Screen.SORTIE_PREP}
    interpreter = TransitionInterpreter(shows, transitions=set(range(1, last + 1)))
    fallback = MockInterpreter({last: Screen.SORTIE_PREP})
    agent = make_agent(
        FakeStream(frames),
        shows,
        ScriptedController([], goals=[]),
        interpreter=interpreter,
        fallback=fallback,
    )

    agent.sense()

    [unsettled] = logged(caplog, "sense unsettled")
    assert unsettled.__dict__["frame_seq"] == last + 1
    assert unsettled.__dict__["first"] is None
    assert fallback.asked == []


def test_different_auto_values_do_not_settle():
    stream = FakeStream([frame(1, 1.0), frame(2, 1.4), frame(3, 1.8)])
    shows = dict.fromkeys(range(1, 4), Screen.SORTIE_PREP)
    agent = make_agent(stream, shows, ScriptedController([], goals=[]))
    agent.interpreter = FakeInterpreter(
        shows, {1: AutoMode.MANUAL, 2: AutoMode.SEMI, 3: AutoMode.SEMI}
    )

    sensed = agent.sense()

    assert sensed is not None
    assert sensed.still == StillWindow(1.4, 1.8, 3)
    assert sensed.auto is UiAutoMode.SEMI


def test_stop_request_during_unsettled_frames_ends_the_loop():
    stop = Event()
    stream = StoppingStream([frame(1, 1.0), frame(2, 1.4), frame(3, 1.8)], stop)
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP, 3: Screen.STORY_STAGE_LIST}
    controller = ScriptedController([], goals=[])

    assert make_agent(stream, shows, controller, stop=stop).run() is RunResult.STOPPED
    assert controller.checked == []


def test_lock_screen_reaches_the_belief_as_a_screen_lock():
    controller = ScriptedController([], goals=[True])
    agent = make_agent(FakeStream(still(1, 1.0)), {1: Screen.POWER_SAVE_LOCK}, controller)

    assert agent.run() is RunResult.DONE
    assert controller.checked[0] == replace(
        start(),
        ui=None,
        ui_basis=UiBasis(UiSource.LOST, 1),
        screen_lock=ScreenLock.ICON,
        history=(Sensed(window(1, 1.0), screen_lock=ScreenLock.ICON),),
    )


def test_sense_reports_a_pass_through_frame_as_passing_and_not_as_a_screen():
    stream = FakeStream([*still(1, 1.0), *still(2, 2.0)])
    shows = {1: Screen.BATTLE_CLEAR_VIEW, 2: Screen.LOADING}
    agent = make_agent(stream, shows, ScriptedController([], goals=[]))

    clear, loading = agent.sense(), agent.sense()

    assert clear is not None and loading is not None
    assert (clear.passing, clear.screen) == (Passing.TAP_TO_CONTINUE, None)
    assert (loading.passing, loading.screen) == (Passing.WAIT, None)


def test_passing_cycle_keeps_the_earlier_prediction_for_the_next_screen(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    plan = ScriptedPlan([step(), step(LIST, "tap_to_continue"), step()])
    controller = ScriptedController([plan], goals=[False, False, False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0), *still(4, 13.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.BATTLE_CLEAR_VIEW, 3: Screen.SORTIE_PREP}
    actuator = FakeActuator()

    assert make_agent(stream, shows, controller, actuator).run() is RunResult.DONE
    assert len(actuator.sent) == 3
    [compared] = logged(caplog, "matches")
    assert compared.__dict__["frame_seq"] == 3
    assert compared.__dict__["same"]
    assert compared.__dict__["in_time"]


def open_sortie_prep() -> Operation:
    outcomes = (
        Outcome("opened", INFO),
        Outcome("refused", UiState(UiScreen.AP_RECOVERY_OVERLAY)),
    )
    return Operation("open", LIST, None, outcomes, DEADLINE, 1.0)


def test_seen_belief_offers_the_successor_screens_and_the_anytime_screens():
    agent = make_agent(FakeStream([]), {}, ScriptedController([], goals=[]))
    agent.uisim = FakeUiSim(operations={UiScreen.STORY_STAGE_LIST: (open_sortie_prep(),)})

    assert agent.candidates(seen(LIST, 1.0)) == {
        Screen.STORY_STAGE_LIST,
        Screen.SORTIE_PREP,
        Screen.POWER_SAVE_LOCK,
        Screen.POWER_SAVE_DIM,
        Screen.LOADING,
        Screen.SIMPLIFY_WEAPON_ANIME,
        Screen.EX_WEAPON_ANIME,
        Screen.BATTLE_CLEAR_VIEW,
        Screen.MAP_PASSING,
    }


def test_lost_belief_offers_every_screen():
    agent = make_agent(FakeStream([]), {}, ScriptedController([], goals=[]))
    lost = replace(seen(LIST, 1.0), ui_basis=UiBasis(UiSource.LOST, 1))

    assert agent.candidates(lost) == frozenset(Screen)


def test_a_screen_that_the_unit_detail_closes_to_offers_every_page_of_it():
    agent = make_agent(FakeStream([]), {}, ScriptedController([], goals=[]))
    agent.uisim = ChartUiSim(load_chart(REAL_STAGES))

    assert {
        Screen.UNIT_DETAIL_STATE,
        Screen.UNIT_DETAIL_ACTION,
        Screen.UNIT_DETAIL_ABILITY,
        Screen.UNIT_DETAIL_SUMMARY,
    } <= agent.candidates(seen(UiState(UiScreen.PLAYER_PHASE_OVERVIEW), 1.0))


def test_sense_logs_a_screen_outside_the_candidates(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.WARNING, logger="ggge_ai_2.agent.loop")
    shows = {1: Screen.BATTLE_SCORE_RESULT}
    agent = make_agent(FakeStream(still(1, 1.0)), shows, ScriptedController([], goals=[]))
    agent.belief = seen(LIST, 1.0)

    agent.sense()

    [record] = logged(caplog, "outside candidates")
    assert record.__dict__["frame_seq"] == 1
    assert record.__dict__["screen"] is Screen.BATTLE_SCORE_RESULT
    assert record.__dict__["candidates"] == sorted(
        screen.value for screen in agent.candidates(agent.belief)
    )


def test_controller_without_a_plan_halts_the_loop():
    controller = ScriptedController([None], goals=[False, False])
    actuator = FakeActuator()
    agent = make_agent(
        FakeStream(still(1, 1.0)), {1: Screen.STORY_STAGE_LIST}, controller, actuator
    )

    assert agent.run() is RunResult.HALTED
    assert controller.thought == [(controller.checked[0], ())]
    assert actuator.sent == []


def test_step_that_passes_the_guard_sends_its_gesture_and_band():
    plan = ScriptedPlan([step()])
    controller = ScriptedController([plan], goals=[False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    actuator = FakeActuator()
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP}

    assert make_agent(stream, shows, controller, actuator).run() is RunResult.DONE
    assert actuator.sent == [(TAP, BAND)]
    assert controller.reviewed == [plan]


def test_step_with_skip_action_cannot_carry_a_gesture():
    with pytest.raises(ValueError, match="skip_action"):
        Step("bad", TAP, (), 0.0, (), skip_action=True)


def test_skip_action_with_use_llm_identify_reuses_the_frame_and_asks_the_fallback_once(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    identify = Step("identify", None, (), 0.0, (), skip_action=True, use_llm_identify=True)
    controller = ScriptedController([ScriptedPlan([identify])], goals=[False, True])
    stream = FakeStream([frame(1, 1.0), frame(1, 1.4)])
    actuator = FakeActuator()
    fallback = MockInterpreter({1: Screen.SORTIE_PREP})
    agent = make_agent(stream, {}, controller, actuator, fallback=fallback)
    agent.uisim = FakeUiSim(operations={UiScreen.STORY_STAGE_LIST: (open_sortie_prep(),)})
    agent.belief = seen(LIST, 1.0)
    expected_candidates = agent.candidates(agent.belief)

    assert agent.run() is RunResult.DONE
    assert actuator.sent == []
    assert logged(caplog, "wait") == []
    assert fallback.asked == [1]
    assert fallback.seen_candidates == [expected_candidates]
    sensed = controller.checked[-1].history[-1]
    assert sensed.screen is UiScreen.SORTIE_PREP
    assert sensed.still == StillWindow(1.0, 1.4, 1)
    assert sensed.fallback_checked


def test_skip_action_with_use_llm_identify_marks_fallback_checked_when_llm_returns_none():
    identify = Step("identify", None, (), 0.0, (), skip_action=True, use_llm_identify=True)
    plan = ScriptedPlan([identify], valid=[False])
    controller = ScriptedController([plan, None], goals=[False, False, False])
    stream = FakeStream([frame(1, 1.0), frame(1, 1.4)])
    fallback = MockInterpreter({})
    agent = make_agent(stream, {}, controller, fallback=fallback)

    assert agent.run() is RunResult.HALTED
    assert fallback.asked == [1]
    sensed = controller.checked[-1].history[-1]
    assert sensed.screen is None
    assert sensed.still == StillWindow(1.0, 1.4, 1)
    assert sensed.fallback_checked


def test_use_llm_identify_without_skip_action_acts_captures_and_falls_back_when_unreadable():
    identify_next = Step("open_info", TAP, BAND, DEADLINE, (), use_llm_identify=True)
    plan = ScriptedPlan([identify_next, identify_next])
    controller = ScriptedController([plan], goals=[False, False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0)])
    actuator = FakeActuator()
    fallback = MockInterpreter({2: Screen.SORTIE_PREP, 3: Screen.BATTLE_SCORE_RESULT})
    shows = {1: Screen.STORY_STAGE_LIST, 3: Screen.SORTIE_PREP}

    assert (
        make_agent(stream, shows, controller, actuator, fallback=fallback).run() is RunResult.DONE
    )
    assert actuator.sent == [(TAP, BAND), (TAP, BAND)]
    assert fallback.asked == [2]
    assert [sensed.fallback_checked for sensed in controller.checked[1].history] == [False, True]
    assert controller.checked[1].ui == INFO
    assert not controller.checked[2].history[-1].fallback_checked


def test_unreadable_cycle_skips_matching_and_keeps_the_earlier_prediction(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    plan = ScriptedPlan([step(), step(), step()])
    controller = ScriptedController([plan], goals=[False, False, False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0), *still(4, 13.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 3: Screen.SORTIE_PREP, 4: Screen.SORTIE_PREP}

    assert make_agent(stream, shows, controller).run() is RunResult.DONE
    [compared] = logged(caplog, "matches")
    assert compared.__dict__["frame_seq"] == 3
    assert compared.__dict__["same"]
    assert compared.__dict__["in_time"]


@dataclass
class UnreachablePlan(ScriptedPlan):
    def next(self, belief: Belief) -> Step:
        raise UnreachableGoal(belief, UiScreen.SORTIE_PREP)


def test_a_plan_without_a_path_to_its_goal_halts_and_logs_the_goal(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.ERROR, logger="ggge_ai_2.agent.loop")
    controller = ScriptedController([UnreachablePlan([])], goals=[False])
    actuator = FakeActuator()
    agent = make_agent(
        FakeStream(still(1, 1.0)), {1: Screen.STORY_STAGE_LIST}, controller, actuator
    )

    assert agent.run() is RunResult.HALTED
    assert actuator.sent == []
    [record] = logged(caplog, "no path to the goal")
    assert record.__dict__["goal"] is UiScreen.SORTIE_PREP


def test_a_think_that_reaches_the_goal_ends_the_run_without_a_step():
    controller = ScriptedController([None], goals=[False, True])
    actuator = FakeActuator()
    agent = make_agent(
        FakeStream(still(1, 1.0)), {1: Screen.STORY_STAGE_LIST}, controller, actuator
    )

    assert agent.run() is RunResult.DONE
    assert actuator.sent == []


def test_mismatches_up_to_the_limit_end_the_plan():
    plan = ScriptedPlan([step()] * MISMATCH_LIMIT)
    controller = ScriptedController([plan, None], goals=[False] * (MISMATCH_LIMIT + 2))
    unchanged = [shot for n in range(1, MISMATCH_LIMIT + 2) for shot in still(n, 10.0 + n)]
    actuator = FakeActuator()
    shows = dict.fromkeys(range(1, MISMATCH_LIMIT + 2), Screen.STORY_STAGE_LIST)

    agent = make_agent(FakeStream(unchanged), shows, controller, actuator)

    assert agent.run() is RunResult.HALTED
    assert len(actuator.sent) == MISMATCH_LIMIT
    assert controller.reviewed == [plan]
    assert len(controller.thought) == 2


def test_new_plan_restarts_the_count():
    first = ScriptedPlan([step()] * MISMATCH_LIMIT)
    second = ScriptedPlan([step()] * 2)
    cycles = MISMATCH_LIMIT + 3
    controller = ScriptedController([first, second, None], goals=[False] * (cycles - 1) + [True])
    frames = [shot for n in range(1, cycles + 1) for shot in still(n, 10.0 + n * 0.5)]
    shows = dict.fromkeys(range(1, cycles + 1), Screen.STORY_STAGE_LIST)

    assert make_agent(FakeStream(frames), shows, controller).run() is RunResult.DONE
    assert len(controller.thought) == 2


def test_match_between_mismatches_restarts_the_count():
    opens = [step()] * MISMATCH_LIMIT
    plan = ScriptedPlan([*opens, step(LIST, "close_info"), step(LIST, "close_info")])
    cycles = MISMATCH_LIMIT + 3
    controller = ScriptedController([plan, None], goals=[False] * (cycles - 1) + [True])
    frames = [shot for n in range(1, cycles + 1) for shot in still(n, 10.0 + n * 0.5)]
    shows = dict.fromkeys(range(1, MISMATCH_LIMIT + 1), Screen.STORY_STAGE_LIST)
    shows[MISMATCH_LIMIT + 1] = Screen.SORTIE_PREP
    shows[MISMATCH_LIMIT + 2] = Screen.SORTIE_PREP

    assert make_agent(FakeStream(frames), shows, controller).run() is RunResult.DONE
    assert len(controller.thought) == 1


def test_belief_equal_to_the_second_expected_belief_is_no_mismatch():
    either = Step("start_battle", TAP, BAND, DEADLINE, (expected(INFO), expected(LIST)))
    plan = ScriptedPlan([either] * MISMATCH_LIMIT)
    cycles = MISMATCH_LIMIT + 1
    controller = ScriptedController([plan, None], goals=[False] * (cycles - 1) + [True])
    frames = [shot for n in range(1, cycles + 1) for shot in still(n, 10.0 + n * 0.5)]
    shows = dict.fromkeys(range(1, cycles + 1), Screen.STORY_STAGE_LIST)

    assert make_agent(FakeStream(frames), shows, controller).run() is RunResult.DONE
    assert len(controller.thought) == 1


def test_step_without_expected_beliefs_builds_no_prediction(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    blind = Step("auto_toggle", TAP, BAND, DEADLINE, ())
    plan = ScriptedPlan([blind] * (MISMATCH_LIMIT + 1))
    cycles = MISMATCH_LIMIT + 2
    controller = ScriptedController([plan, None], goals=[False] * (cycles - 1) + [True])
    frames = [shot for n in range(1, cycles + 1) for shot in still(n, 10.0 + n * 0.5)]
    shows = dict.fromkeys(range(1, cycles + 1), Screen.STORY_STAGE_LIST)
    actuator = FakeActuator()

    assert make_agent(FakeStream(frames), shows, controller, actuator).run() is RunResult.DONE
    assert len(actuator.sent) == MISMATCH_LIMIT + 1
    assert logged(caplog, "matches") == []
    assert len(controller.thought) == 1


def test_wait_step_sends_no_gesture_and_is_compared_on_the_next_cycle(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 5.0)
    wait = Step("enemy_turn", None, (), DEADLINE, (expected(INFO),))
    plan = ScriptedPlan([wait, wait])
    controller = ScriptedController([plan], goals=[False, False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 6.0), *still(3, 7.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP, 3: Screen.SORTIE_PREP}
    actuator = FakeActuator()

    assert make_agent(stream, shows, controller, actuator).run() is RunResult.DONE
    assert actuator.sent == []
    [first] = logged(caplog, "matches")
    assert first.__dict__["same"]
    assert first.__dict__["in_time"]
    assert len(logged(caplog, "wait")) == 2


def test_invalid_plan_is_reviewed_and_replaced():
    plan = ScriptedPlan([step()], valid=[False])
    controller = ScriptedController([plan, None], goals=[False, False, False])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP}

    assert make_agent(stream, shows, controller).run() is RunResult.HALTED
    assert controller.reviewed == [plan]
    assert controller.thought[1][1] == (plan,)


def test_blocked_gesture_leaves_nothing_to_compare(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    plan = ScriptedPlan([step(), step(LIST, "close_info"), step(LIST, "close_info")])
    controller = ScriptedController([plan], goals=[False, False, False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0), *still(4, 13.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP, 3: Screen.SORTIE_PREP}
    actuator = FakeActuator(blocks=[False, True, True])

    assert make_agent(stream, shows, controller, actuator).run() is RunResult.DONE
    assert len(logged(caplog, "matches")) == 1


def test_stop_request_ends_the_loop_between_cycles():
    stop = Event()
    stop.set()
    agent = make_agent(FakeStream([]), {}, ScriptedController([], goals=[]), stop=stop)

    assert agent.run() is RunResult.STOPPED


def test_run_log_records_one_line_per_cycle_and_saves_only_the_mismatching_frame(
    tmp_path: Path,
):
    plan = ScriptedPlan([step(), step(LIST, "close_info"), step()])
    controller = ScriptedController([plan], goals=[False, False, False, True])
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0), *still(4, 13.0)])
    shows = {
        1: Screen.STORY_STAGE_LIST,
        2: Screen.SORTIE_PREP,
        3: Screen.SORTIE_PREP,
        4: Screen.SORTIE_PREP,
    }
    run_dir = tmp_path / "run"

    with FrameFiles(run_dir) as files:
        agent = make_agent(stream, shows, controller, runlog=RunLog(run_dir, files))
        assert agent.run() is RunResult.DONE

    lines = (run_dir / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert [
        (r["frame_seq"], r["interpreted"], r["expected"], r["matched"], r["step"]) for r in records
    ] == [
        (1, "story_stage_list", [], None, "open_info"),
        (2, "sortie_prep", ["sortie_prep"], True, "close_info"),
        (3, "sortie_prep", ["story_stage_list"], False, "open_info"),
        (4, "sortie_prep", ["sortie_prep"], None, None),
    ]
    names = ["000001.png", "000002.png", "000003.png", "000004.png"]
    assert [r["frame"] for r in records] == names
    assert [r["time"] for r in records] == [1.0, 11.0, 12.0, 13.0]
    assert sorted(path.name for path in (run_dir / "frames").iterdir()) == names


def test_run_log_records_the_auto_mode_value(tmp_path: Path):
    stream = FakeStream(still(1, 1.0))
    shows = {1: Screen.BATTLE_INFO_PREVIEW}
    run_dir = tmp_path / "run"
    agent = make_agent(
        stream,
        shows,
        ScriptedController([], goals=[True]),
        runlog=RunLog(run_dir, FrameFiles(run_dir)),
    )
    agent.interpreter = FakeInterpreter(shows, {1: AutoMode.SEMI})

    assert agent.run() is RunResult.DONE
    lines = (run_dir / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["auto"] for line in lines] == ["semi"]


def _menu_chart() -> Chart:
    def screen(name: str, *targets: UiScreen) -> ScreenChart:
        return ScreenChart((Transition(name, RatioRect(0.4, 0.4, 0.6, 0.6), targets, DEADLINE),))

    menu = frozenset({UiScreen.BATTLE_MAIN_SETTING})
    return Chart(
        screens={
            UiScreen.PLAYER_PHASE_OVERVIEW: screen("menu", UiScreen.BATTLE_MAIN_SETTING),
            UiScreen.BATTLE_MAIN_SETTING: screen(
                "close", UiScreen.SELECT_ACTION_IN_BATTLE, UiScreen.PLAYER_PHASE_OVERVIEW
            ),
        },
        groups=(Group("battle_menu", menu, menu),),
    )


def test_close_of_a_group_that_the_loop_saw_open_returns_to_the_screen_before():
    uisim = ChartUiSim(_menu_chart())
    overview_ui = UiState(UiScreen.PLAYER_PHASE_OVERVIEW)
    overview = replace(start(), ui=overview_ui)
    (menu,) = uisim.successors(overview_ui, ())
    plan = ScriptedPlan([operation_step(menu, overview, uisim, (1, 1)), step()])
    agent = make_agent(
        FakeStream([*still(1, 1.0), *still(2, 11.0), *still(3, 12.0)]),
        {
            1: Screen.PLAYER_PHASE_OVERVIEW,
            2: Screen.BATTLE_MAIN_SETTING,
            3: Screen.BATTLE_MAIN_SETTING,
        },
        ScriptedController([plan], goals=[False, False, True]),
    )
    agent.uisim = uisim
    agent.belief = overview

    assert agent.run() is RunResult.DONE
    history = screen_history(agent.belief)
    (close,) = uisim.successors(UiState(UiScreen.BATTLE_MAIN_SETTING), history)
    assert [outcome.then.screen for outcome in close.outcomes] == [UiScreen.PLAYER_PHASE_OVERVIEW]


def screen_sized(seq: int, at: float) -> list[Frame]:
    image = np.zeros((1080, 2340, 3), np.uint8)
    return [Frame(image, at - 0.5, seq), Frame(image, at, seq)]


def test_run_log_records_the_gesture_of_a_tap_step_and_none_for_a_wait_step(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.loop")
    monkeypatch.setattr("ggge_ai_2.agent.loop.now", lambda: 11.2)
    tap = Step("open_info", Tap((1011, 544)), BAND, DEADLINE, (expected(INFO),))
    wait = Step("enemy_turn", None, (), DEADLINE, (expected(INFO),))
    controller = ScriptedController([ScriptedPlan([tap, wait])], goals=[False, False, True])
    stream = FakeStream([*screen_sized(1, 1.0), *screen_sized(2, 11.0), *screen_sized(3, 12.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP, 3: Screen.SORTIE_PREP}
    run_dir = tmp_path / "run"

    agent = make_agent(stream, shows, controller, runlog=RunLog(run_dir, FrameFiles(run_dir)))

    assert agent.run() is RunResult.DONE
    lines = (run_dir / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    assert [(r["step"], r["gesture"]) for r in records] == [
        ("open_info", "tap 0.432,0.504"),
        ("enemy_turn", None),
        (None, None),
    ]
    assert [record.getMessage() for record in caplog.records if record.name.endswith(".cycle")] == [
        "#1 seen=story_stage_list believed=story_stage_list exp=[] ok=None"
        " step=open_info tap 0.432,0.504",
        "#2 seen=sortie_prep believed=sortie_prep exp=[sortie_prep] ok=True step=enemy_turn",
        "#3 seen=sortie_prep believed=sortie_prep exp=[sortie_prep] ok=None step=None",
    ]


def seen(ui: UiState, at: float) -> Belief:
    return Belief(
        ui,
        UiBasis(UiSource.SEEN, 1),
        FakeDomain(),
        history=(Sensed(window(1, at), ui.screen, auto=ui.auto, unit_list=ui.unit_list),),
    )


def predicted() -> Predicted:
    return Predicted((expected(INFO),), DISPATCHED.t1 + DEADLINE)


def compare(belief: Belief, predicted: Predicted) -> bool:
    return make_agent(FakeStream([]), {}, ScriptedController([], goals=[])).matches(
        belief, predicted
    )


def test_prediction_takes_the_expected_belief_and_the_deadline_from_the_step():
    agent = make_agent(FakeStream([]), {}, ScriptedController([], goals=[]))
    sent = step()

    assert agent.predict(sent, DISPATCHED) == Predicted(sent.expected, DISPATCHED.t1 + DEADLINE)


def test_belief_with_the_expected_ui_in_time_matches():
    assert compare(seen(INFO, 11.0), predicted())


def test_belief_still_only_after_the_deadline_does_not_match():
    late = DISPATCHED.t1 + DEADLINE + 1.0

    assert not compare(seen(INFO, late), predicted())


def test_belief_with_another_ui_does_not_match():
    assert not compare(seen(LIST, 11.0), predicted())


def test_belief_still_locked_after_an_unlock_does_not_match():
    still_locked = replace(seen(INFO, 11.0), screen_lock=ScreenLock.ICON)

    assert not compare(still_locked, predicted())


def test_each_cycle_is_one_trace_with_its_number():
    exporter = recorded_spans()
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = dict.fromkeys(range(1, 3), Screen.STORY_STAGE_LIST)
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False, True])

    assert make_agent(stream, shows, controller).run() is RunResult.DONE

    cycles = named(exporter, "cycle")
    assert [span.attributes["cycle"] for span in cycles if span.attributes] == [1, 2]
    assert len({span.context.trace_id for span in cycles if span.context}) == 2
    assert len({str(span.attributes["execution.id"]) for span in cycles if span.attributes}) == 1


def test_the_cycle_span_gives_the_frame_and_the_step():
    exporter = recorded_spans()
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = dict.fromkeys(range(1, 3), Screen.STORY_STAGE_LIST)
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False, True])

    make_agent(stream, shows, controller).run()

    first, last = (dict(span.attributes or {}) for span in named(exporter, "cycle"))
    assert first["frame_seq"] == 1
    assert first["step"] == "open_info"
    assert last["frame_seq"] == 2
    assert "step" not in last


def test_settle_and_capture_are_children_of_the_cycle():
    exporter = recorded_spans()
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = dict.fromkeys(range(1, 3), Screen.STORY_STAGE_LIST)
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False, True])

    make_agent(stream, shows, controller).run()

    cycles = {span.context.span_id: span for span in named(exporter, "cycle") if span.context}
    settles = named(exporter, "settle")
    assert len(settles) == 2
    assert all(span.parent is not None and span.parent.span_id in cycles for span in settles)
    traces = {span.context.trace_id for span in cycles.values() if span.context}
    captures = named(exporter, "capture")
    assert len(captures) == 4
    assert {span.context.trace_id for span in captures if span.context} == traces


def test_two_runs_have_two_execution_ids_and_count_from_one():
    exporter = recorded_spans()
    shows = dict.fromkeys(range(1, 3), Screen.STORY_STAGE_LIST)
    agent = make_agent(FakeStream(still(1, 1.0)), shows, ScriptedController([], goals=[True]))
    agent.run()
    agent.stream = FakeStream(still(2, 11.0))
    agent.plan_controller = ScriptedController([], goals=[True])

    agent.run()

    attributes = [dict(span.attributes or {}) for span in named(exporter, "cycle")]
    assert [item["cycle"] for item in attributes] == [1, 1]
    assert attributes[0]["execution.id"] != attributes[1]["execution.id"]


def test_steps_jsonl_gives_the_trace_id_of_the_cycle(tmp_path: Path):
    exporter = recorded_spans()
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = dict.fromkeys(range(1, 3), Screen.STORY_STAGE_LIST)
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False, True])
    runlog = RunLog(tmp_path / "run", FrameFiles(tmp_path / "run"))

    make_agent(stream, shows, controller, runlog=runlog).run()

    lines = (tmp_path / "run" / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    given = [json.loads(line)["trace_id"] for line in lines]
    cycles = named(exporter, "cycle")
    assert given == [f"{span.context.trace_id:032x}" for span in cycles if span.context]


def test_steps_jsonl_gives_no_trace_id_without_a_recording_span(tmp_path: Path):
    stream = FakeStream(still(1, 1.0))
    shows = {1: Screen.STORY_STAGE_LIST}
    runlog = RunLog(tmp_path / "run", FrameFiles(tmp_path / "run"))
    agent = make_agent(stream, shows, ScriptedController([], goals=[True]), runlog=runlog)
    agent.tracer = NoOpTracer()

    agent.run()

    [line] = (tmp_path / "run" / "steps.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["trace_id"] is None


@dataclass
class FailingActuator:
    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        raise RuntimeError("the device is gone")


def test_an_exception_in_a_cycle_marks_its_span_as_an_error():
    exporter = recorded_spans()
    stream = FakeStream(still(1, 1.0))
    shows = {1: Screen.STORY_STAGE_LIST}
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False])
    agent = make_agent(stream, shows, controller)
    agent.actuator = FailingActuator()

    with pytest.raises(RuntimeError):
        agent.run()

    [cycle] = named(exporter, "cycle")
    assert cycle.status.status_code is StatusCode.ERROR


def test_the_traced_plan_controller_puts_the_planner_spans_under_the_cycle():
    exporter = recorded_spans()
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = dict.fromkeys(range(1, 3), Screen.STORY_STAGE_LIST)
    controller = ScriptedController([ScriptedPlan([step()])], goals=[False, True])
    agent = make_agent(stream, shows, controller)
    agent.plan_controller = TracedPlanController(controller)

    assert agent.run() is RunResult.DONE

    first_cycle = named(exporter, "cycle")[0].context
    assert first_cycle is not None
    for name in ("think", "next"):
        [span] = named(exporter, name)
        assert span.parent is not None and span.parent.span_id == first_cycle.span_id
    assert len(named(exporter, "goal_reached")) == 2
    [review] = named(exporter, "review")
    assert review.context is not None and review.context.trace_id != first_cycle.trace_id


def test_agent_records_decision_intent_before_dispatching_act(tmp_path: Path):
    seen_during_act: list[tuple[DecisionRecord, ...]] = []
    decisions = DecisionLog(path=tmp_path / "run" / "decisions.jsonl")

    @dataclass
    class ObservingActuator:
        def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
            seen_during_act.append(decisions.records)
            return DISPATCHED

    planned = Step(
        "tap_empty",
        TAP,
        BAND,
        DEADLINE,
        (expected(INFO),),
        intent=TapEmptyIntent(ScreenCell((2, 3))),
        excluded_frames=frozenset({99}),
    )
    stream = FakeStream([*still(1, 1.0), *still(2, 11.0)])
    shows = {1: Screen.STORY_STAGE_LIST, 2: Screen.SORTIE_PREP}
    controller = ScriptedController([ScriptedPlan([planned])], goals=[False, True])
    agent = make_agent(stream, shows, controller)
    agent.decisions = decisions
    agent.actuator = ObservingActuator()

    assert agent.run() is RunResult.DONE

    expected_record = DecisionRecord(
        frame_seq=1,
        step="tap_empty",
        intent=TapEmptyIntent(ScreenCell((2, 3))),
        excluded_frames=frozenset({99}),
    )
    assert seen_during_act == [(expected_record,)]
    assert DecisionLog.load(tmp_path / "run" / "decisions.jsonl").records == (expected_record,)
