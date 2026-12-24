from __future__ import annotations

from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.trace import StatusCode

from ggge_ai_2.actuator.contract import (
    Actuator,
    Dispatch,
    Gesture,
    GestureBlocked,
    Rect,
    Swipe,
    Tap,
)

tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class TracedActuator:
    inner: Actuator

    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        with tracer.start_as_current_span(
            "gesture",
            attributes={"gesture.kind": _kind(gesture)},
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                return self.inner.dispatch(gesture, band)
            except GestureBlocked:
                span.set_attribute("blocked", True)
                raise
            except Exception as error:
                span.record_exception(error)
                span.set_status(StatusCode.ERROR)
                raise


def _kind(gesture: Gesture) -> str:
    if isinstance(gesture, Tap):
        return "tap"
    if isinstance(gesture, Swipe):
        return "swipe"
    return "key"
