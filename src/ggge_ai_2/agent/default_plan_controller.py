from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol

from ggge_ai_2.agent.belief import Belief
from ggge_ai_2.agent.contract import Evidence, Plan, Step, UnreachableGoal
from ggge_ai_2.agent.ui_steps import any_operation, operation_step, screen_history
from ggge_ai_2.uisearch.contract import AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import UiScreen, UiSim


class Reflex(Protocol):
    def still_valid(self, belief: Belief, evidence: Evidence) -> bool: ...

    def react(self, belief: Belief, evidence: Evidence) -> Step | None: ...


@dataclass(frozen=True)
class PlanReflex:
    plan: Plan

    def still_valid(self, belief: Belief, evidence: Evidence) -> bool:
        return self.plan.still_valid(belief, evidence)

    def react(self, belief: Belief, evidence: Evidence) -> Step | None:
        return self.plan.next(belief, evidence) if self.plan.still_valid(belief, evidence) else None


@dataclass(frozen=True)
class DefaultPlanController:
    BATTLE_MAP: ClassVar[UiScreen] = UiScreen.PLAYER_PHASE_OVERVIEW

    reflexes: tuple[Reflex, ...]
    uisim: UiSim
    search: UiSearch
    screen: tuple[int, int]

    def goal_reached(self, belief: Belief) -> bool:
        # TODO(#105): the stage goal.
        return False

    def think(
        self, belief: Belief, evidence: Evidence, history: Sequence[object]
    ) -> ReflexPlan | None:
        # TODO(#105): before the map, check AUTO and '顯示方格'. On the map, give an
        #     unrecorded map to the map sync plan and a recorded map to the battle
        #     plan. After the map is explored, leave the stage.
        if belief.ui.screen is self.BATTLE_MAP:
            return None
        to_map = UiShiftPlan(self.BATTLE_MAP, self.uisim, self.search, self.screen)
        return ReflexPlan(self.reflexes, to_map)

    def review(self, plan: ReflexPlan, belief: Belief) -> object:
        # TODO: the shape of a review is deferred.
        return plan


@dataclass(frozen=True)
class UiShiftPlan:
    goal: UiScreen
    uisim: UiSim
    search: UiSearch
    screen: tuple[int, int]

    def still_valid(self, belief: Belief, evidence: Evidence) -> bool:
        match self.search.first_move(belief.ui, screen_history(belief), self.goal, any_operation):
            case UiMove():
                return True
            case AlreadyAtGoal():
                return False
            case Unreachable():
                raise UnreachableGoal(belief, self.goal)

    def next(self, belief: Belief, evidence: Evidence) -> Step:
        match self.search.first_move(belief.ui, screen_history(belief), self.goal, any_operation):
            case UiMove(operation):
                return operation_step(operation, belief, self.uisim, self.screen)
            case AlreadyAtGoal():
                raise AssertionError("the main loop takes a step only from a valid plan")
            case Unreachable():
                raise UnreachableGoal(belief, self.goal)


@dataclass(frozen=True)
class ReflexPlan:
    reflexes: tuple[Reflex, ...]
    inner: Plan

    def still_valid(self, belief: Belief, evidence: Evidence) -> bool:
        return any(r.still_valid(belief, evidence) for r in self.reflexes) or (
            self.inner.still_valid(belief, evidence)
        )

    def next(self, belief: Belief, evidence: Evidence) -> Step:
        return self._react(belief, evidence) or self.inner.next(belief, evidence)

    def _react(self, belief: Belief, evidence: Evidence) -> Step | None:
        for reflex in self.reflexes:
            step = reflex.react(belief, evidence)
            if step is not None:
                return step
        return None
