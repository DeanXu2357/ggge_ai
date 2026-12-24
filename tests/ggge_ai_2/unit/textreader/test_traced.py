from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pytest
from opentelemetry.trace import StatusCode

from ggge_ai_2.textreader.contract import TextKind
from ggge_ai_2.textreader.traced import TracedTextReader
from tests.ggge_ai_2.spans import named, recorded_spans

IMAGE = np.zeros((4, 4, 3), np.uint8)


@dataclass
class Fixed:
    lines: tuple[str, ...] | None = ("光束步槍",)
    name: str | None = "機動戰士鋼彈"
    error: Exception | None = None

    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        if self.error is not None:
            raise self.error
        return self.lines

    def to_chinese(self, lines: tuple[str, ...]) -> str | None:
        if self.error is not None:
            raise self.error
        return self.name


def test_read_returns_the_inner_lines_in_one_span():
    exporter = recorded_spans()

    assert TracedTextReader(Fixed()).read(IMAGE, TextKind.NAME) == ("光束步槍",)

    [span] = named(exporter, "text_read")
    assert dict(span.attributes or {}) == {"text.op": "read", "text.kind": "name"}


def test_to_chinese_returns_the_inner_name_in_one_span():
    exporter = recorded_spans()

    assert TracedTextReader(Fixed()).to_chinese(("GUNDAM",)) == "機動戰士鋼彈"

    [span] = named(exporter, "text_read")
    assert dict(span.attributes or {}) == {"text.op": "to_chinese"}


def test_an_exception_ends_the_span_as_an_error():
    exporter = recorded_spans()

    with pytest.raises(RuntimeError):
        TracedTextReader(Fixed(error=RuntimeError("down"))).read(IMAGE, TextKind.TEXT)

    [span] = named(exporter, "text_read")
    assert span.status.status_code is StatusCode.ERROR
