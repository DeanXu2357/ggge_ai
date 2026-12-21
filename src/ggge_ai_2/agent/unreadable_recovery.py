from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from ggge_ai_2.actuator.contract import Tap
from ggge_ai_2.agent.contract import Plan, PlanController, Step
from ggge_ai_2.belief.contract import Belief, Sensed, UiSource

log = logging.getLogger(__name__)

# From the first settled frame of an unreadable screen, wait this many seconds for the
# local rules to read the screen before tapping the safe point.
UNREADABLE_WAIT = 5.0
# Top-center hits zero non-fullscreen buttons in 'assets/ui_stages/stages.json'.
SAFE_TAP_RATIO: tuple[float, float] = (0.5, 0.02)
# Stop when fallback-recognized pass-through frames do not progress for this many seconds.
PASSING_STALL_TIMEOUT = 60.0


def is_unreadable(belief: Belief) -> bool:
    return (
        belief.ui_basis.source is UiSource.LOST
        and belief.screen_lock is None
        and belief.passing is None
    )


def _latest(belief: Belief) -> Sensed | None:
    return belief.history[-1] if belief.history else None


def _last_readable(belief: Belief) -> Sensed | None:
    return next(
        (
            sensed
            for sensed in reversed(belief.history)
            if sensed.screen is not None
            or sensed.screen_lock is not None
            or sensed.passing is not None
        ),
        None,
    )


def _still_until(belief: Belief) -> float:
    still = belief.current_still
    return 0.0 if still is None else still.until


def _frame_seq(belief: Belief) -> int | None:
    still = belief.current_still
    return belief.ui_basis.frame_seq if still is None else still.frame_seq


class _NoInnerReview:
    """Placeholder review emitted when recovery ran without an inner plan."""


_NO_INNER_REVIEW = _NoInnerReview()


@dataclass
class _RecoveryState:
    first_unreadable_seq: int | None = None
    wait_since: float | None = None
    tapped: bool = False
    passing_stall_since: float | None = None
    passing_stall_seq: int | None = None

    def is_exhausted(self, belief: Belief) -> bool:
        latest = _latest(belief)
        return self.tapped and latest is not None and latest.fallback_checked

    def is_passing_stalled(self, belief: Belief, timeout: float) -> bool:
        latest = _latest(belief)
        if (
            belief.passing is None
            or latest is None
            or not latest.fallback_checked
            or self.passing_stall_since is None
        ):
            return False
        return _still_until(belief) - self.passing_stall_since >= timeout

    def on_readable(self, belief: Belief) -> None:
        latest = _latest(belief)
        if belief.passing is not None and latest is not None and latest.fallback_checked:
            self.wait_since = None
            if self.passing_stall_since is None:
                self.passing_stall_since = _still_until(belief)
                self.passing_stall_seq = _frame_seq(belief)
            return
        self.first_unreadable_seq = None
        self.wait_since = None
        self.tapped = False
        self.passing_stall_since = None
        self.passing_stall_seq = None

    def next_step(
        self,
        belief: Belief,
        screen: tuple[int, int],
        unreadable_wait: float,
        safe_tap_ratio: tuple[float, float],
    ) -> Step:
        latest = _latest(belief)
        fallback_checked = latest is not None and latest.fallback_checked
        now_at = _still_until(belief)
        if self.first_unreadable_seq is None:
            self.first_unreadable_seq = _frame_seq(belief)
        if self.tapped:
            return Step(
                "unreadable_screen__llm_identify",
                None,
                (),
                0.0,
                (),
                skip_action=True,
                use_llm_identify=True,
            )
        if self.wait_since is None:
            last_readable = _last_readable(belief)
            prefer_llm = last_readable is None or last_readable.fallback_checked
            if prefer_llm and not fallback_checked:
                return Step(
                    "unreadable_screen__llm_identify",
                    None,
                    (),
                    0.0,
                    (),
                    skip_action=True,
                    use_llm_identify=True,
                )
            self.wait_since = now_at
        if now_at - self.wait_since < unreadable_wait:
            return Step("unreadable_screen__wait", None, (), 0.0, ())
        width, height = screen
        rx, ry = safe_tap_ratio
        self.tapped = True
        return Step(
            "unreadable_screen__tap",
            Tap((round(width * rx), round(height * ry))),
            (),
            0.0,
            (),
        )


@dataclass
class HandleUnreadablePlan[P: Plan]:
    inner: P | None
    state: _RecoveryState
    screen: tuple[int, int]
    unreadable_wait: float
    safe_tap_ratio: tuple[float, float]
    passing_stall_timeout: float

    def still_valid(self, belief: Belief) -> bool:
        if is_unreadable(belief):
            return not self.state.is_exhausted(belief)
        if self.state.is_passing_stalled(belief, self.passing_stall_timeout):
            return False
        if self.inner is None:
            return False
        return self.inner.still_valid(belief)

    def next(self, belief: Belief) -> Step:
        if is_unreadable(belief):
            return self.state.next_step(
                belief, self.screen, self.unreadable_wait, self.safe_tap_ratio
            )
        self.state.on_readable(belief)
        assert self.inner is not None, "the main loop takes a step only from a valid plan"
        return self.inner.next(belief)


@dataclass
class HandleUnreadablePlanController[P: Plan]:
    inner: PlanController[P]
    screen: tuple[int, int]
    unreadable_wait: float = UNREADABLE_WAIT
    safe_tap_ratio: tuple[float, float] = SAFE_TAP_RATIO
    passing_stall_timeout: float = PASSING_STALL_TIMEOUT
    _state: _RecoveryState = field(default_factory=_RecoveryState, init=False)

    def goal_reached(self, belief: Belief) -> bool:
        if is_unreadable(belief):
            return False
        return self.inner.goal_reached(belief)

    def think(self, belief: Belief, history: Sequence[object]) -> HandleUnreadablePlan[P] | None:
        if is_unreadable(belief):
            if self._state.is_exhausted(belief):
                since = (
                    self._state.first_unreadable_seq
                    if self._state.first_unreadable_seq is not None
                    else _frame_seq(belief)
                )
                log.error(
                    "guard on an unreadable screen",
                    extra={"unreadable_since_frame_seq": since},
                )
                return None
            return self._wrap(None)
        if self._state.is_passing_stalled(belief, self.passing_stall_timeout):
            log.error(
                "guard on a stalled passing screen",
                extra={
                    "passing": belief.passing,
                    "stall_since_frame_seq": self._state.passing_stall_seq,
                    "frame_seq": _frame_seq(belief),
                },
            )
            return None
        self._state.on_readable(belief)
        inner_history: tuple[object, ...] = tuple(
            item for item in history if not isinstance(item, _NoInnerReview)
        )
        inner_plan = self.inner.think(belief, inner_history)
        if inner_plan is None:
            return None
        return self._wrap(inner_plan)

    def review(self, plan: HandleUnreadablePlan[P], belief: Belief) -> object:
        if plan.inner is None:
            return _NO_INNER_REVIEW
        return self.inner.review(plan.inner, belief)

    def _wrap(self, inner: P | None) -> HandleUnreadablePlan[P]:
        return HandleUnreadablePlan(
            inner,
            self._state,
            self.screen,
            self.unreadable_wait,
            self.safe_tap_ratio,
            self.passing_stall_timeout,
        )
