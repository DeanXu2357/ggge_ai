from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from opentelemetry import trace

from ggge_ai_2.agent.contract import Plan, PlanController, Step
from ggge_ai_2.belief.contract import Belief

tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class TracedPlan[P: Plan]:
    inner: P

    def still_valid(self, belief: Belief) -> bool:
        with tracer.start_as_current_span("still_valid") as span:
            span.set_attribute("plan.type", type(self.inner).__name__)
            valid = self.inner.still_valid(belief)
            span.set_attribute("valid", valid)
            return valid

    def next(self, belief: Belief) -> Step:
        with tracer.start_as_current_span("next") as span:
            span.set_attribute("plan.type", type(self.inner).__name__)
            step = self.inner.next(belief)
            span.set_attribute("step", step.name)
            return step


@dataclass(frozen=True)
class TracedPlanController[P: Plan]:
    inner: PlanController[P]

    def goal_reached(self, belief: Belief) -> bool:
        with tracer.start_as_current_span("goal_reached") as span:
            reached = self.inner.goal_reached(belief)
            span.set_attribute("reached", reached)
            return reached

    def think(self, belief: Belief, history: Sequence[object]) -> TracedPlan[P] | None:
        with tracer.start_as_current_span("think") as span:
            plan = self.inner.think(belief, history)
            if plan is None:
                return None
            span.set_attribute("plan.type", type(plan).__name__)
            return TracedPlan(plan)

    def review(self, plan: TracedPlan[P], belief: Belief) -> object:
        with tracer.start_as_current_span("review"):
            return self.inner.review(plan.inner, belief)
