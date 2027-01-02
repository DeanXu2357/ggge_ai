from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from ggge_ai_2.actuator.contract import Gesture, Rect
from ggge_ai_2.belief.contract import Belief
from ggge_ai_2.belief.decisions import DecisionIntent
from ggge_ai_2.uisim.contract import UiScreen


@dataclass(frozen=True)
class Step:
    name: str
    gesture: Gesture | None
    band: tuple[Rect, ...]
    deadline: float
    expected: tuple[Belief, ...]
    skip_action: bool = False
    use_llm_identify: bool = False
    intent: DecisionIntent | None = None
    excluded_frames: frozenset[int] = frozenset()

    def __post_init__(self) -> None:
        if self.skip_action and self.gesture is not None:
            raise ValueError("a step with skip_action=True cannot carry a gesture")


class UnreachableGoal(Exception):
    def __init__(self, belief: Belief, goal: UiScreen) -> None:
        super().__init__(goal.value)
        self.belief = belief
        self.goal = goal


class Plan(Protocol):
    """`still_valid` is the precondition: the plan can give a step for this belief.
    `still_valid` has no side effects.

    The loop calls `next` at most once per cycle. The loop calls `next` only after
    `still_valid` returned True. `next` can change the state of the plan.

    A step with `expected=()` makes no prediction.
    """

    def still_valid(self, belief: Belief) -> bool: ...

    def next(self, belief: Belief) -> Step: ...


class PlanController[P: Plan](Protocol):
    """`think` can reach the goal itself. It then returns None, and `goal_reached` returns True
    for the same belief.
    """

    def goal_reached(self, belief: Belief) -> bool: ...

    def think(self, belief: Belief, history: Sequence[object]) -> P | None: ...

    def review(self, plan: P, belief: Belief) -> object: ...
