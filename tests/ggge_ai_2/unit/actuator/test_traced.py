from __future__ import annotations

from dataclasses import dataclass

import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.actuator.contract import Dispatch, Gesture, GestureBlocked, Key, Rect, Swipe, Tap
from ggge_ai_2.actuator.traced import TracedActuator
from tests.ggge_ai_2.spans import named, recorded_spans

DISPATCHED = Dispatch(1.0, 1.1)


@dataclass
class Fixed:
    error: Exception | None = None

    def dispatch(self, gesture: Gesture, band: tuple[Rect, ...]) -> Dispatch:
        if self.error is not None:
            raise self.error
        return DISPATCHED


@pytest.mark.parametrize(
    ("gesture", "kind"),
    [(Tap((1, 2)), "tap"), (Swipe((1, 2), (3, 4), 0.5), "swipe"), (Key("BACK"), "key")],
)
def test_dispatch_returns_the_inner_times_in_one_span(gesture: Gesture, kind: str):
    exporter = recorded_spans()

    assert TracedActuator(Fixed()).dispatch(gesture, ()) == DISPATCHED

    [span] = named(exporter, "gesture")
    assert dict(span.attributes or {}) == {"gesture.kind": kind}


def test_a_blocked_gesture_ends_the_span_without_an_error():
    exporter = recorded_spans()

    with pytest.raises(GestureBlocked):
        TracedActuator(Fixed(GestureBlocked())).dispatch(Tap((1, 2)), ())

    [span] = named(exporter, "gesture")
    assert span.status.status_code is StatusCode.UNSET
    assert (span.attributes or {})["blocked"] is True


def test_another_exception_marks_the_span_as_an_error():
    exporter = recorded_spans()

    with pytest.raises(RuntimeError):
        TracedActuator(Fixed(RuntimeError("gone"))).dispatch(Tap((1, 2)), ())

    [span] = named(exporter, "gesture")
    assert span.status.status_code is StatusCode.ERROR
