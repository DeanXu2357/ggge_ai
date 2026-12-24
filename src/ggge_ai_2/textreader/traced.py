from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from opentelemetry import trace

from ggge_ai_2.textreader.contract import TextKind, TextReader

tracer = trace.get_tracer(__name__)


@dataclass(frozen=True)
class TracedTextReader:
    inner: TextReader

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        attributes = {"text.op": "read", "text.kind": kind.value}
        with tracer.start_as_current_span("text_read", attributes=attributes):
            return self.inner.read(image, kind)

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        with tracer.start_as_current_span("text_read", attributes={"text.op": "to_chinese"}):
            return self.inner.to_chinese(lines)
