from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from ggge_ai_2.agent.contract import Step
from ggge_ai_2.agent.traced import TracedPlan, TracedPlanController
from ggge_ai_2.belief.contract import Belief, UiBasis, UiSource
from ggge_ai_2.uisim.contract import UiScreen, UiState
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.spans import named, recorded_spans

BELIEF = Belief(UiState(UiScreen.STORY_STAGE_LIST), UiBasis(UiSource.SEEN, 1), FakeDomain())
STEP = Step("tap_start", None, (), 1.0, ())


@dataclass
class FakePlan:
    valid: bool = True

    def still_valid(self, belief: Belief) -> bool:
        return self.valid

    def next(self, belief: Belief) -> Step:
        return STEP


@dataclass
class FakeController:
    plan: FakePlan | None = field(default_factory=FakePlan)
    reviewed: list[FakePlan] = field(default_factory=list[FakePlan])

    def goal_reached(self, belief: Belief) -> bool:
        return True

    def think(self, belief: Belief, history: Sequence[object]) -> FakePlan | None:
        return self.plan

    def review(self, plan: FakePlan, belief: Belief) -> object:
        self.reviewed.append(plan)
        return "reviewed"


def test_goal_reached_is_one_span_with_the_inner_answer():
    exporter = recorded_spans()

    assert TracedPlanController(FakeController()).goal_reached(BELIEF)

    [span] = named(exporter, "goal_reached")
    assert dict(span.attributes or {}) == {"reached": True}


def test_think_wraps_the_new_plan_and_names_its_type():
    exporter = recorded_spans()
    inner = FakeController()

    plan = TracedPlanController(inner).think(BELIEF, ())

    assert plan is not None and plan.inner is inner.plan
    [span] = named(exporter, "think")
    assert dict(span.attributes or {}) == {"plan.type": "FakePlan"}


def test_think_without_a_plan_gives_none_and_no_plan_type():
    exporter = recorded_spans()

    assert TracedPlanController(FakeController(plan=None)).think(BELIEF, ()) is None

    [span] = named(exporter, "think")
    assert dict(span.attributes or {}) == {}


def test_review_gives_the_inner_plan_to_the_inner_controller():
    exporter = recorded_spans()
    inner = FakeController()
    plan = FakePlan()

    assert TracedPlanController(inner).review(TracedPlan(plan), BELIEF) == "reviewed"

    assert inner.reviewed == [plan]
    assert len(named(exporter, "review")) == 1


def test_still_valid_and_next_are_spans_with_the_plan_type_and_the_answer():
    exporter = recorded_spans()
    plan = TracedPlan(FakePlan())

    assert plan.still_valid(BELIEF)
    assert plan.next(BELIEF) == STEP

    [valid] = named(exporter, "still_valid")
    assert dict(valid.attributes or {}) == {"plan.type": "FakePlan", "valid": True}
    [step] = named(exporter, "next")
    assert dict(step.attributes or {}) == {"plan.type": "FakePlan", "step": "tap_start"}
