from __future__ import annotations

from dataclasses import dataclass, replace

import pytest

from ggge_ai_2.actuator.contract import Tap
from ggge_ai_2.agent.belief import Belief, Passing, UiBasis, UiSource
from ggge_ai_2.agent.contract import Evidence, Step, UnreachableGoal
from ggge_ai_2.agent.default_plan_controller import PlanReflex, ReflexPlan, UiShiftPlan
from ggge_ai_2.agent.generic_plans import PassingWaitPlan
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.contract import DangerBand, Operation, Outcome, UiScreen, UiState, UiTap
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.fakes.uisim import FakeUiSim

LIST = UiState(UiScreen.STORY_STAGE_LIST)
PREP = UiState(UiScreen.SORTIE_PREP)
NO_READINGS = Evidence(())


def belief() -> Belief:
    return Belief(LIST, UiBasis(UiSource.SEEN, 1), FakeDomain(), None)


PLAN_STEP = Step("plan", Tap((1, 1)), (), 1.0, (belief(),))
REFLEX_STEP = Step("reflex", Tap((2, 2)), (), 1.0, (belief(),))


@dataclass(frozen=True)
class StubPlan:
    valid: bool

    def still_valid(self, belief: Belief, evidence: Evidence) -> bool:
        return self.valid

    def next(self, belief: Belief, evidence: Evidence) -> Step:
        return PLAN_STEP


@dataclass(frozen=True)
class StubReflex:
    step: Step | None

    def still_valid(self, belief: Belief, evidence: Evidence) -> bool:
        return self.step is not None

    def react(self, belief: Belief, evidence: Evidence) -> Step | None:
        return self.step


def test_reflex_step_comes_before_the_plan_and_keeps_the_plan_valid():
    plan = ReflexPlan((StubReflex(REFLEX_STEP),), StubPlan(valid=False))

    assert plan.next(belief(), NO_READINGS) == REFLEX_STEP
    assert plan.still_valid(belief(), NO_READINGS)


def test_without_a_reflex_the_plan_gives_the_step_and_the_validity():
    plan = ReflexPlan((StubReflex(None),), StubPlan(valid=False))

    assert plan.next(belief(), NO_READINGS) == PLAN_STEP
    assert not plan.still_valid(belief(), NO_READINGS)


def test_plan_reflex_adapts_a_generic_plan():
    reflex = PlanReflex(PassingWaitPlan())
    wait = replace(belief(), passing=Passing.WAIT)

    assert not reflex.still_valid(belief(), NO_READINGS)
    assert reflex.react(belief(), NO_READINGS) is None
    assert reflex.still_valid(wait, NO_READINGS)
    assert reflex.react(wait, NO_READINGS) == PassingWaitPlan().next(wait, NO_READINGS)
    assert ReflexPlan((reflex,), StubPlan(valid=True)).next(
        wait, NO_READINGS
    ) == PassingWaitPlan().next(wait, NO_READINGS)


def test_shift_plan_step_is_the_step_of_its_first_operation():
    operation = Operation("open", LIST, UiTap((0.5, 0.5)), (Outcome("prep", PREP),), 2.0, 1.0)
    uisim = FakeUiSim(
        bands={UiScreen.STORY_STAGE_LIST: DangerBand()},
        operations={UiScreen.STORY_STAGE_LIST: (operation,)},
    )
    plan = UiShiftPlan(PREP.screen, uisim, BfsUiSearch(uisim), (2340, 1080))

    assert plan.still_valid(belief(), NO_READINGS)
    assert plan.next(belief(), NO_READINGS) == operation_step(
        operation, belief(), uisim, plan.screen
    )


def test_shift_plan_on_its_goal_is_not_valid():
    uisim = FakeUiSim()
    plan = UiShiftPlan(LIST.screen, uisim, BfsUiSearch(uisim), (2340, 1080))

    assert not plan.still_valid(belief(), NO_READINGS)


def test_shift_plan_without_a_path_to_its_goal_raises_an_unreachable_goal():
    uisim = FakeUiSim()
    plan = UiShiftPlan(PREP.screen, uisim, BfsUiSearch(uisim), (2340, 1080))

    with pytest.raises(UnreachableGoal) as raised:
        plan.still_valid(belief(), NO_READINGS)

    assert raised.value.goal is PREP.screen
