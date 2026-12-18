from __future__ import annotations

from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.trace import StatusCode

from ggge_ai_2.interpreter.contract import Interpreter, Screen, Situation, TransitionFrame
from ggge_ai_2.stream.contract import Frame

tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class TracedInterpreter:
    inner: Interpreter
    role: str

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        attributes = {"interpreter.role": self.role, "frame_seq": frame.seq}
        with tracer.start_as_current_span(
            "interpret",
            attributes=attributes,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                situation = self.inner.interpret(frame, candidates)
            except TransitionFrame:
                span.set_attribute("transition", True)
                raise
            except Exception as error:
                span.record_exception(error)
                span.set_status(StatusCode.ERROR)
                raise
            if situation is not None:
                span.set_attribute("screen", situation.screen.value)
            return situation
