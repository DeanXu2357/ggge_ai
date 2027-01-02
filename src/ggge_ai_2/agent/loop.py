from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from threading import Event
from uuid import uuid4

from opentelemetry import trace
from opentelemetry.trace import Tracer, format_trace_id

from ggge_ai_2.actuator.contract import Actuator, Dispatch, Gesture, GestureBlocked, Key, Tap
from ggge_ai_2.agent.clock import Instant, now
from ggge_ai_2.agent.contract import (
    Plan,
    PlanController,
    Step,
    UnreachableGoal,
)
from ggge_ai_2.agent.map_reading import map_reading
from ggge_ai_2.agent.runlog import RunLog, StepRecord
from ggge_ai_2.agent.unit_detail_reading import unit_detail_reading
from ggge_ai_2.belief.contract import (
    Belief,
    ElementReading,
    OptionReading,
    Passing,
    Phase,
    ScreenLock,
    Sensed,
    UiSource,
    screen_history,
)
from ggge_ai_2.belief.decisions import DecisionLog, DecisionRecord
from ggge_ai_2.interpreter.contract import (
    AutoMode,
    Interpreter,
    Screen,
    Situation,
    TransitionFrame,
)
from ggge_ai_2.stream.contract import Frame, StillWindow, Stream
from ggge_ai_2.stream.files import frame_name
from ggge_ai_2.uisim.contract import (
    UiAutoMode,
    UiScreen,
    UiSim,
    UiState,
    UiUnitList,
)

log = logging.getLogger(__name__)
cycle_log = logging.getLogger(f"{__name__}.cycle")

MISMATCH_LIMIT = 3
# A transition frame is read again on a frame this many seconds later. After this many
# transition frames in a row, the last one is a frame that the interpreter cannot read.
TRANSITION_GAP = 0.3
TRANSITION_LIMIT = 10
PASSING_SCREENS = {
    Screen.LOADING: Passing.WAIT,
    Screen.SIMPLIFY_WEAPON_ANIME: Passing.WAIT,
    Screen.EX_WEAPON_ANIME: Passing.WAIT,
    Screen.MAP_PASSING: Passing.WAIT,
    Screen.BATTLE_CLEAR_VIEW: Passing.TAP_TO_CONTINUE,
}
ANYTIME_SCREENS = frozenset(
    screen for screen in Screen if screen.value not in {ui.value for ui in UiScreen}
)


class RunResult(StrEnum):
    DONE = "done"
    HALTED = "halted"
    STOPPED = "stopped"


@dataclass(frozen=True)
class Predicted:
    beliefs: tuple[Belief, ...]
    deadline: Instant


@dataclass
class Agent[P: Plan]:
    stream: Stream
    actuator: Actuator
    interpreter: Interpreter
    fallback: Interpreter
    uisim: UiSim
    plan_controller: PlanController[P]
    belief: Belief
    stop: Event = field(default_factory=Event)
    runlog: RunLog | None = None
    first_delay: float = 0.0
    pair_gap: float = 0.0
    decisions: DecisionLog = field(default_factory=DecisionLog)
    tracer: Tracer = field(default_factory=lambda: trace.get_tracer(__name__))
    _step_at: Instant = field(default=0.0, init=False)
    _frame: Frame | None = field(default=None, init=False)
    _still: StillWindow | None = field(default=None, init=False)
    _situation: Situation | None = field(default=None, init=False)
    _outside_candidates: bool = field(default=False, init=False)
    _candidates: frozenset[Screen] = field(default_factory=lambda: frozenset(Screen), init=False)

    def run(self) -> RunResult:
        plan: P | None = None
        predicted: Predicted | None = None
        mismatches = 0
        history: list[object] = []
        use_llm_identify = False
        reuse_frame = False
        execution_id = uuid4().hex
        cycle = 0
        while not self.stop.is_set():
            cycle += 1
            attributes = {"cycle": cycle, "execution.id": execution_id}
            with self.tracer.start_as_current_span("cycle", attributes=attributes):
                if use_llm_identify:
                    sensed = self._sense_with_llm(reuse_frame)
                    use_llm_identify = False
                    reuse_frame = False
                else:
                    sensed = self.sense()
                if sensed is None:
                    break
                self.belief = self.belief.update(sensed)

                if self.plan_controller.goal_reached(self.belief):
                    if plan is not None:
                        history.append(self.plan_controller.review(plan, self.belief))
                    self._record(predicted, None, None)
                    return RunResult.DONE

                passing = self.belief.passing is not None
                skip_match = passing or _unreadable(self.belief)
                matched: bool | None = None
                if not skip_match:
                    matched = None if predicted is None else self.matches(self.belief, predicted)
                    mismatches = mismatches + 1 if matched is False else 0
                effect_failed = mismatches >= MISMATCH_LIMIT

                try:
                    plan_invalid = plan is not None and not plan.still_valid(self.belief)

                    if plan is None or effect_failed or plan_invalid:
                        if plan is not None:
                            history.append(self.plan_controller.review(plan, self.belief))
                        plan = self.plan_controller.think(self.belief, history)
                        mismatches = 0
                        if plan is None:
                            self._record(predicted, matched, None)
                            if self.plan_controller.goal_reached(self.belief):
                                return RunResult.DONE
                            return RunResult.HALTED

                    step = plan.next(self.belief)
                except UnreachableGoal as unreachable:
                    log.error(
                        "no path to the goal",
                        extra={
                            "goal": unreachable.goal,
                            "believed_ui": unreachable.belief.ui,
                            "history": screen_history(unreachable.belief),
                        },
                    )
                    self._record(predicted, matched, None)
                    return RunResult.HALTED
                if self.belief.current_still is not None:
                    self.decisions.record(
                        DecisionRecord(
                            frame_seq=self.belief.current_still.frame_seq,
                            step=step.name,
                            intent=step.intent,
                            excluded_frames=step.excluded_frames,
                        )
                    )
                dispatch: Dispatch | None = None
                if not step.skip_action:
                    dispatch = self.act(step)
                if step.use_llm_identify:
                    use_llm_identify = True
                    reuse_frame = step.skip_action
                self._record(predicted, matched, step)
                if not skip_match:
                    if dispatch is None or not step.expected:
                        predicted = None
                    else:
                        predicted = self.predict(step, dispatch)
        return RunResult.STOPPED

    def sense(self) -> Sensed | None:
        started = now()
        candidates = self.candidates(self.belief)
        self._candidates = candidates
        with self.tracer.start_as_current_span("settle"):
            first, first_situation = self._interpret(
                self._capture(self._step_at + self.first_delay), candidates
            )
            while True:
                if self.stop.is_set():
                    return None
                second, situation = self._interpret(
                    self._capture(first.captured_at + self.pair_gap), candidates
                )
                if _reading(situation) == _reading(first_situation):
                    break
                log.info(
                    "sense unsettled",
                    extra={
                        "frame_seq": second.seq,
                        "first": _reading(first_situation),
                        "second": _reading(situation),
                    },
                )
                first, first_situation = second, situation
        still = StillWindow(first.captured_at, second.captured_at, second.seq)
        return self._build_sensed(second, still, candidates, situation, started)

    def _sense_with_llm(self, reuse_frame: bool) -> Sensed | None:
        started = now()
        if reuse_frame and self._frame is not None and self._still is not None:
            frame, still, candidates = self._frame, self._still, self._candidates
        else:
            sensed = self.sense()
            if sensed is None or self._situation is not None:
                return sensed
            assert self._frame is not None and self._still is not None
            frame, still, candidates = self._frame, self._still, self._candidates
        with self.tracer.start_as_current_span("identify"):
            situation = self.fallback.interpret(frame, candidates)
        return self._build_sensed(
            frame, still, candidates, situation, started, fallback_checked=True
        )

    def _build_sensed(
        self,
        frame: Frame,
        still: StillWindow,
        candidates: frozenset[Screen],
        situation: Situation | None,
        started: Instant,
        *,
        fallback_checked: bool = False,
    ) -> Sensed:
        self._frame, self._still, self._situation = frame, still, situation
        self._outside_candidates = situation is not None and situation.screen not in candidates
        if situation is not None and self._outside_candidates:
            log.warning(
                "outside candidates",
                extra={
                    "frame_seq": frame.seq,
                    "screen": situation.screen,
                    "candidates": sorted(screen.value for screen in candidates),
                },
            )
        locks = {Screen.POWER_SAVE_LOCK: ScreenLock.ICON, Screen.POWER_SAVE_DIM: ScreenLock.DIM}
        screen_lock = None if situation is None else locks.get(situation.screen)
        passing = None if situation is None else PASSING_SCREENS.get(situation.screen)
        readable = screen_lock is None and passing is None
        reading = None if situation is None or situation.map is None else map_reading(situation.map)
        detail = (
            None
            if situation is None or situation.unit_detail is None
            else unit_detail_reading(situation.unit_detail)
        )
        log.info(
            "sense",
            extra={
                "frame_seq": frame.seq,
                "still_since": still.since,
                "still_until": still.until,
                "waited": now() - started,
                "recognized": situation is not None,
            },
        )
        observed = _situation_to_ui(situation) if readable else None
        return Sensed(
            still,
            screen=None if observed is None else observed.screen,
            screen_lock=screen_lock,
            passing=passing,
            auto=None if observed is None else observed.auto,
            unit_list=None if observed is None else observed.unit_list,
            phase=None
            if situation is None or situation.phase is None
            else Phase(situation.phase.value),
            turn=None if situation is None else situation.turn,
            map=reading,
            detail=detail,
            fallback_checked=fallback_checked,
            options=()
            if situation is None
            else tuple(
                OptionReading(option.name, option.box, option.selected, option.locked)
                for option in situation.options
            ),
            page_button_locked=situation is not None and situation.page_button_locked,
            elements=()
            if situation is None
            else tuple(
                ElementReading(item.element, item.content, item.box) for item in situation.elements
            ),
        )

    def candidates(self, belief: Belief) -> frozenset[Screen]:
        ui = belief.ui
        if ui is None or belief.ui_basis.source is not UiSource.SEEN:
            return frozenset(Screen)
        nexts = {ui.screen.value}
        for operation in self.uisim.successors(ui, screen_history(belief)):
            nexts.update(outcome.then.screen.value for outcome in operation.outcomes)
        # TODO: This is a temporary solution until the OpenCV work is complete. A swipe on
        #     the map can become a long press and open the unit detail. No operation leads
        #     to the unit detail. The screens that its close returns to offer it. It opens on
        #     the page that was open last, so they offer every page.
        unit_detail = UiState(UiScreen.UNIT_DETAIL_SUMMARY)
        if any(
            outcome.then.screen is ui.screen
            for operation in self.uisim.successors(unit_detail, ())
            for outcome in operation.outcomes
        ):
            nexts.update(
                screen.value
                for screen in (
                    UiScreen.UNIT_DETAIL_STATE,
                    UiScreen.UNIT_DETAIL_ACTION,
                    UiScreen.UNIT_DETAIL_ABILITY,
                    UiScreen.UNIT_DETAIL_SUMMARY,
                )
            )
        known = frozenset(screen for screen in Screen if screen.value in nexts)
        return known | ANYTIME_SCREENS

    def matches(self, belief: Belief, predicted: Predicted) -> bool:
        still = belief.current_still
        in_time = still is not None and still.since <= predicted.deadline
        same = any(
            replace(expected, ui_basis=belief.ui_basis, history=belief.history) == belief
            for expected in predicted.beliefs
        )
        log.info(
            "matches",
            extra={
                "frame_seq": None if still is None else still.frame_seq,
                "in_time": in_time,
                "same": same,
            },
        )
        return in_time and same

    def act(self, step: Step) -> Dispatch | None:
        name = step.name
        gesture = step.gesture
        if gesture is None:
            at = now()
            self._step_at = at
            log.info("wait", extra={"step": name})
            return Dispatch(at, at)
        try:
            dispatch = self.actuator.dispatch(gesture, step.band)
        except GestureBlocked:
            log.info("blocked", extra={"step": name})
            return None
        self._step_at = dispatch.t1
        log.info(
            "act", extra={"step": name, "gesture": gesture, "t0": dispatch.t0, "t1": dispatch.t1}
        )
        return dispatch

    def predict(self, step: Step, dispatch: Dispatch) -> Predicted:
        return Predicted(step.expected, dispatch.t1 + step.deadline)

    def _record(self, predicted: Predicted | None, matched: bool | None, step: Step | None) -> None:
        assert self._frame is not None, "a cycle records only after sense returns a frame"
        frame = self._frame
        ui, passing = self.belief.ui, self.belief.passing
        height, width = frame.image.shape[:2]
        gesture = None if step is None else step.gesture
        cycle = trace.get_current_span()
        cycle.set_attribute("frame_seq", frame.seq)
        if step is not None:
            cycle.set_attribute("step", step.name)
        context = cycle.get_span_context()
        entry = StepRecord(
            frame_seq=frame.seq,
            time=frame.captured_at,
            interpreted=None if self._situation is None else self._situation.screen.value,
            believed=None if ui is None else ui.screen.value,
            auto=None if ui is None or ui.auto is None else ui.auto.value,
            passing=None if passing is None else passing.value,
            expected=()
            if predicted is None
            else tuple(
                None if belief.ui is None else belief.ui.screen.value
                for belief in predicted.beliefs
            ),
            matched=matched,
            outside_candidates=self._outside_candidates,
            step=None if step is None else step.name,
            gesture=None if gesture is None else _gesture_text(gesture, width, height),
            frame=frame_name(frame.seq),
            trace_id=format_trace_id(context.trace_id) if context.is_valid else None,
        )
        cycle_log.info(_cycle_summary(entry), extra=asdict(entry))
        if self.runlog is not None:
            self.runlog.record(entry, frame)

    def _interpret(
        self, frame: Frame, candidates: frozenset[Screen]
    ) -> tuple[Frame, Situation | None]:
        """Read the frame, or a later frame in place of a transition frame."""
        transitions = 0
        while True:
            try:
                situation = self.interpreter.interpret(frame, candidates)
            except TransitionFrame:
                transitions += 1
                log.info(
                    "transition frame", extra={"frame_seq": frame.seq, "in_a_row": transitions}
                )
                if transitions < TRANSITION_LIMIT:
                    frame = self._capture(frame.captured_at + TRANSITION_GAP)
                    continue
                situation = None
            return frame, situation

    def _capture(self, not_before: Instant) -> Frame:
        with self.tracer.start_as_current_span("capture") as span:
            frame = self.stream.latest()
            while frame.captured_at < not_before:
                frame = self.stream.latest()
            span.set_attribute("frame_seq", frame.seq)
            return frame


def _unreadable(belief: Belief) -> bool:
    return (
        belief.ui_basis.source is UiSource.LOST
        and belief.screen_lock is None
        and belief.passing is None
    )


def _gesture_text(gesture: Gesture, width: int, height: int) -> str:
    def ratio(point: tuple[int, int]) -> str:
        return f"{point[0] / width:.3f},{point[1] / height:.3f}"

    if isinstance(gesture, Tap):
        return f"tap {ratio(gesture.point)}"
    if isinstance(gesture, Key):
        return f"key {gesture.code}"
    return f"swipe {ratio(gesture.start)}->{ratio(gesture.end)} {gesture.duration:.2f}s"


def _cycle_summary(entry: StepRecord) -> str:
    action = "None" if entry.step is None else entry.step
    if entry.gesture is not None:
        action = f"{action} {entry.gesture}"
    return (
        f"#{entry.frame_seq} seen={entry.interpreted} believed={entry.believed}"
        f" exp=[{','.join(str(screen) for screen in entry.expected)}] ok={entry.matched} step={action}"
    )


def _reading(situation: Situation | None) -> tuple[Screen, AutoMode | None] | None:
    return None if situation is None else (situation.screen, situation.auto)


def _situation_to_ui(situation: Situation | None) -> UiState | None:
    if situation is None:
        return None
    auto = None if situation.auto is None else UiAutoMode(situation.auto.value)
    unit_list = None if situation.unit_list is None else UiUnitList(situation.unit_list.value)
    return UiState(UiScreen(situation.screen.value), auto, unit_list)
