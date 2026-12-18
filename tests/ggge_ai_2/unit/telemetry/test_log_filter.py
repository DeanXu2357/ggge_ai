from __future__ import annotations

import logging

from opentelemetry import trace

from ggge_ai_2.telemetry.log_filter import TraceContextFilter
from tests.ggge_ai_2.spans import recorded_spans


def record() -> logging.LogRecord:
    return logging.makeLogRecord({"msg": "sense"})


def test_a_record_inside_a_span_gets_the_ids_of_the_span():
    recorded_spans()
    with trace.get_tracer("t").start_as_current_span("cycle") as span:
        line = record()
        kept = TraceContextFilter().filter(line)

    context = span.get_span_context()
    assert kept is True
    assert vars(line)["trace_id"] == f"{context.trace_id:032x}"
    assert vars(line)["span_id"] == f"{context.span_id:016x}"


def test_a_record_outside_a_span_gets_no_ids():
    line = record()

    assert TraceContextFilter().filter(line) is True
    assert "trace_id" not in vars(line)
    assert "span_id" not in vars(line)
