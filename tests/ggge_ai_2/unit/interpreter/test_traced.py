from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.interpreter.contract import Screen, Situation, TransitionFrame
from ggge_ai_2.interpreter.traced import TracedInterpreter
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.spans import named, recorded_spans

FRAME = Frame(np.zeros((1, 1, 3), np.uint8), 1.0, 7)


@dataclass
class Fixed:
    situation: Situation | None = None
    error: Exception | None = None

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        if self.error is not None:
            raise self.error
        return self.situation


def test_interpret_returns_the_inner_situation_in_one_span():
    exporter = recorded_spans()
    situation = Situation(7, Screen.STORY_STAGE_LIST)

    given = TracedInterpreter(Fixed(situation), "primary").interpret(FRAME, frozenset())

    assert given == situation
    [span] = named(exporter, "interpret")
    assert dict(span.attributes or {}) == {
        "interpreter.role": "primary",
        "frame_seq": 7,
        "screen": "story_stage_list",
    }


def test_interpret_gives_no_screen_when_the_inner_recognizes_none():
    exporter = recorded_spans()

    assert TracedInterpreter(Fixed(), "fallback").interpret(FRAME, frozenset()) is None

    [span] = named(exporter, "interpret")
    assert "screen" not in (span.attributes or {})


def test_a_transition_frame_ends_the_span_without_an_error():
    exporter = recorded_spans()

    with pytest.raises(TransitionFrame):
        TracedInterpreter(Fixed(error=TransitionFrame(7)), "primary").interpret(FRAME, frozenset())

    [span] = named(exporter, "interpret")
    assert span.status.status_code is StatusCode.UNSET
    assert (span.attributes or {})["transition"] is True


def test_another_exception_marks_the_span_as_an_error():
    exporter = recorded_spans()

    with pytest.raises(RuntimeError):
        TracedInterpreter(Fixed(error=RuntimeError("broken")), "primary").interpret(
            FRAME, frozenset()
        )

    [span] = named(exporter, "interpret")
    assert span.status.status_code is StatusCode.ERROR
