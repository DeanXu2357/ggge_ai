from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from ggge_ai_2.actuator.contract import Tap
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.agent.unreadable_recovery import (
    PASSING_STALL_TIMEOUT,
    SAFE_TAP_RATIO,
    UNREADABLE_WAIT,
    HandleUnreadablePlanController,
)
from ggge_ai_2.belief.contract import Belief, Passing, Sensed, UiBasis, UiSource
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import UiScreen, UiState
from tests.ggge_ai_2.fakes.domain import FakeDomain

SCREEN = (2340, 1080)
SAFE_TAP = Tap((round(SCREEN[0] * SAFE_TAP_RATIO[0]), round(SCREEN[1] * SAFE_TAP_RATIO[1])))
OVERVIEW = UiState(UiScreen.PLAYER_PHASE_OVERVIEW)
LIST = UiState(UiScreen.STORY_STAGE_LIST)
INNER_STEP = Step("inner_step", Tap((10, 20)), (), 1.0, ())


def logged(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == message]


def initial() -> Belief:
    return Belief(LIST, UiBasis(UiSource.ASSUMED), FakeDomain())


def see(
    belief: Belief,
    seq: int,
    since: float,
    until: float,
    screen: UiScreen | None = None,
    *,
    passing: Passing | None = None,
    fallback_checked: bool = False,
) -> Belief:
    return belief.update(
        Sensed(
            StillWindow(since, until, seq),
            screen=screen,
            passing=passing,
            fallback_checked=fallback_checked,
        )
    )


@dataclass
class StubPlan:
    valid: bool = True

    def still_valid(self, belief: Belief) -> bool:
        return self.valid

    def next(self, belief: Belief) -> Step:
        return INNER_STEP


@dataclass
class StubController:
    plan: StubPlan | None = field(default_factory=StubPlan)
    goals: list[Belief] = field(default_factory=list[Belief])
    goal_result: bool = False
    histories: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])
    reviewed: list[StubPlan] = field(default_factory=list[StubPlan])

    def goal_reached(self, belief: Belief) -> bool:
        self.goals.append(belief)
        return self.goal_result

    def think(self, belief: Belief, history: Sequence[object]) -> StubPlan | None:
        self.histories.append(tuple(history))
        return self.plan

    def review(self, plan: StubPlan, belief: Belief) -> object:
        self.reviewed.append(plan)
        return plan


def test_transition_first_after_local_rule_waits_from_until_taps_asks_llm_and_halts(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.ERROR, logger="ggge_ai_2.agent.unreadable_recovery")
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.0, 1.0, OVERVIEW.screen, fallback_checked=False)
    plan = controller.think(b1, ())
    assert plan is not None

    # First unreadable frame spans 10 seconds before settling; wait must count from 'until' (11.0).
    b2 = see(b1, 2, 1.0, 11.0)
    assert plan.still_valid(b2)
    wait1 = plan.next(b2)
    assert wait1.name == "unreadable_screen__wait"
    assert wait1.gesture is None
    assert not wait1.skip_action
    assert not wait1.use_llm_identify

    # Just before UNREADABLE_WAIT has elapsed from 11.0.
    b3 = see(b2, 3, 11.0, 11.0 + UNREADABLE_WAIT - 0.1)
    assert plan.still_valid(b3)
    assert plan.next(b3).name == "unreadable_screen__wait"

    # At UNREADABLE_WAIT from 11.0, tap the safe point once.
    b4 = see(b3, 4, 15.0, 11.0 + UNREADABLE_WAIT)
    assert plan.still_valid(b4)
    tap = plan.next(b4)
    assert tap.name == "unreadable_screen__tap"
    assert tap.gesture == SAFE_TAP
    assert not tap.skip_action
    assert not tap.use_llm_identify

    # Still unreadable after the tap: request one LLM identify without action.
    b5 = see(b4, 5, 16.5, 17.0)
    assert plan.still_valid(b5)
    identify = plan.next(b5)
    assert identify.name == "unreadable_screen__llm_identify"
    assert identify.skip_action
    assert identify.use_llm_identify
    assert identify.gesture is None

    # LLM also returns None: exhausted, think halts and logs the first unreadable frame seq.
    b6 = see(b5, 6, 16.5, 17.0, fallback_checked=True)
    assert not plan.still_valid(b6)
    controller.review(plan, b6)
    assert controller.think(b6, ()) is None
    [record] = logged(caplog, "guard on an unreadable screen")
    assert record.__dict__["unreadable_since_frame_seq"] == 2


def test_llm_first_at_startup_requests_identify_immediately_without_waiting_or_tapping():
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.5, 1.0)
    plan = controller.think(b1, ())
    assert plan is not None
    assert plan.still_valid(b1)
    step = plan.next(b1)
    assert step.name == "unreadable_screen__llm_identify"
    assert step.skip_action
    assert step.use_llm_identify


def test_llm_first_after_llm_screen_falls_back_to_wait_tap_identify_halt_when_llm_returns_none(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.ERROR, logger="ggge_ai_2.agent.unreadable_recovery")
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.5, 1.0, LIST.screen, fallback_checked=True)
    plan = controller.think(b1, ())
    assert plan is not None

    b2 = see(b1, 2, 1.5, 2.0)
    assert plan.next(b2).name == "unreadable_screen__llm_identify"

    b3 = see(b2, 3, 1.5, 2.0, fallback_checked=True)
    assert plan.still_valid(b3)
    assert plan.next(b3).name == "unreadable_screen__wait"

    b4 = see(b3, 4, 2.0 + UNREADABLE_WAIT - 0.5, 2.0 + UNREADABLE_WAIT)
    tap = plan.next(b4)
    assert tap.name == "unreadable_screen__tap"
    assert tap.gesture == SAFE_TAP

    b5 = see(b4, 5, 8.0, 8.5)
    assert plan.next(b5).name == "unreadable_screen__llm_identify"

    b6 = see(b5, 6, 8.0, 8.5, fallback_checked=True)
    assert not plan.still_valid(b6)
    assert controller.think(b6, ()) is None
    [record] = logged(caplog, "guard on an unreadable screen")
    assert record.__dict__["unreadable_since_frame_seq"] == 2


def test_fallback_passing_after_tap_keeps_tapped_stalls_then_halts_and_resets_on_operable(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.ERROR, logger="ggge_ai_2.agent.unreadable_recovery")
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.0, 1.0, OVERVIEW.screen, fallback_checked=False)
    plan = controller.think(b1, ())
    assert plan is not None
    b2 = see(b1, 2, 1.0, 2.0)
    assert plan.next(b2).name == "unreadable_screen__wait"
    b3 = see(b2, 3, 2.0 + UNREADABLE_WAIT - 0.5, 2.0 + UNREADABLE_WAIT)
    assert plan.next(b3).name == "unreadable_screen__tap"

    # LLM sees LOADING after the tap.
    b4 = see(b3, 4, 8.0, 8.5, passing=Passing.WAIT, fallback_checked=True)
    assert plan.still_valid(b4)
    assert plan.next(b4) == INNER_STEP

    # Next unreadable frame must NOT tap a second time; it asks LLM directly.
    b5 = see(b4, 5, 9.0, 9.5)
    assert plan.still_valid(b5)
    assert plan.next(b5).name == "unreadable_screen__llm_identify"

    # Stalled LOADING past PASSING_STALL_TIMEOUT halts cleanly.
    b6 = see(
        b5,
        6,
        8.0 + PASSING_STALL_TIMEOUT,
        8.5 + PASSING_STALL_TIMEOUT,
        passing=Passing.WAIT,
        fallback_checked=True,
    )
    assert not plan.still_valid(b6)
    assert controller.think(b6, ()) is None
    [record] = logged(caplog, "guard on a stalled passing screen")
    assert record.__dict__["passing"] is Passing.WAIT
    assert record.__dict__["stall_since_frame_seq"] == 4
    assert record.__dict__["frame_seq"] == 6

    # An operable screen resets state so a later unreadable screen waits again.
    b7 = see(b6, 7, 70.0, 71.0, OVERVIEW.screen, fallback_checked=False)
    recovered = controller.think(b7, ())
    assert recovered is not None
    b8 = see(b7, 8, 71.5, 72.0)
    assert recovered.next(b8).name == "unreadable_screen__wait"


def test_still_valid_has_no_side_effects_when_called_repeatedly():
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.0, 1.0, OVERVIEW.screen, fallback_checked=False)
    plan = controller.think(b1, ())
    assert plan is not None

    b2 = see(b1, 2, 1.0, 2.0)
    assert plan.still_valid(b2)
    assert plan.still_valid(b2)

    # Because still_valid did not record wait_since at 2.0, frame at 10.0 still starts waiting.
    b3 = see(b2, 3, 9.5, 10.0)
    assert plan.still_valid(b3)
    assert plan.next(b3).name == "unreadable_screen__wait"


def test_inner_plan_is_preserved_across_transient_unreadable_wait():
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.0, 1.0, OVERVIEW.screen, fallback_checked=False)
    plan = controller.think(b1, ())
    assert plan is not None
    inner_plan = plan.inner

    b2 = see(b1, 2, 1.5, 2.0)
    assert plan.still_valid(b2)
    assert plan.next(b2).name == "unreadable_screen__wait"

    b3 = see(b2, 3, 2.5, 3.0, OVERVIEW.screen, fallback_checked=False)
    assert plan.still_valid(b3)
    assert plan.next(b3) == INNER_STEP
    assert plan.inner is inner_plan
    assert inner.reviewed == []


def test_no_inner_review_is_filtered_from_history_passed_to_inner_think():
    inner = StubController()
    controller = HandleUnreadablePlanController(inner, SCREEN)

    b1 = see(initial(), 1, 0.0, 1.0, OVERVIEW.screen, fallback_checked=False)
    first = controller.think(b1, ())
    assert first is not None
    real_review = controller.review(first, b1)

    b2 = see(b1, 2, 1.5, 2.0)
    recovery_plan = controller.think(b2, (real_review,))
    assert recovery_plan is not None
    assert recovery_plan.inner is None
    placeholder = controller.review(recovery_plan, b2)
    assert inner.reviewed == [first.inner]

    b3 = see(b2, 3, 2.5, 3.0, OVERVIEW.screen, fallback_checked=False)
    assert controller.think(b3, (real_review, placeholder)) is not None
    assert inner.histories[-1] == (real_review,)


def test_goal_reached_skips_inner_on_unreadable_and_delegates_on_readable():
    inner = StubController(goal_result=True)
    controller = HandleUnreadablePlanController(inner, SCREEN)

    unreadable = see(initial(), 1, 0.0, 1.0)
    assert not controller.goal_reached(unreadable)
    assert inner.goals == []

    readable = see(unreadable, 2, 1.0, 2.0, LIST.screen, fallback_checked=True)
    assert controller.goal_reached(readable)
    assert inner.goals == [readable]
