from __future__ import annotations

import base64
import json
import re
from pathlib import Path
from typing import Any

from google.protobuf import json_format
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.trace import TracerProvider

from ggge_ai_2.telemetry.setup import tracer_provider

RUN_ID = "20261218-120000"
COMMIT = "f82f4cba"
STAGE = "stage-1"


def provider(tmp_path: Path) -> TracerProvider:
    return tracer_provider(tmp_path / "spans.jsonl", RUN_ID, COMMIT, STAGE)


def lines(tmp_path: Path) -> list[dict[str, Any]]:
    text = (tmp_path / "spans.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def spans_of(line: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        span
        for resource in line["resourceSpans"]
        for scope in resource["scopeSpans"]
        for span in scope["spans"]
    ]


def spans(tmp_path: Path) -> list[dict[str, Any]]:
    return [span for line in lines(tmp_path) for span in spans_of(line)]


def test_each_line_is_one_otlp_request_with_the_resource_of_the_run(tmp_path: Path):
    traces = provider(tmp_path)
    with traces.get_tracer("t").start_as_current_span("cycle"):
        pass
    traces.shutdown()

    [line] = lines(tmp_path)
    [resource] = line["resourceSpans"]
    attributes = {
        item["key"]: item["value"]["stringValue"]
        for item in resource["resource"]["attributes"]
        if "stringValue" in item["value"]
    }
    assert attributes["service.name"] == "ggge-ai-agent"
    assert attributes["run.id"] == RUN_ID
    assert attributes["git.commit"] == COMMIT
    assert attributes["stage.id"] == STAGE


def test_ids_are_lowercase_hex(tmp_path: Path):
    traces = provider(tmp_path)
    tracer = traces.get_tracer("t")
    with tracer.start_as_current_span("cycle"):
        with tracer.start_as_current_span("settle"):
            pass
    traces.shutdown()

    by_name = {span["name"]: span for span in spans(tmp_path)}
    cycle, settle = by_name["cycle"], by_name["settle"]
    assert re.fullmatch("[0-9a-f]{32}", cycle["traceId"])
    assert re.fullmatch("[0-9a-f]{16}", cycle["spanId"])
    assert re.fullmatch("[0-9a-f]{16}", settle["parentSpanId"])
    assert settle["traceId"] == cycle["traceId"]
    assert settle["parentSpanId"] == cycle["spanId"]


def test_enums_are_integers(tmp_path: Path):
    traces = provider(tmp_path)
    with traces.get_tracer("t").start_as_current_span("cycle"):
        pass
    traces.shutdown()

    [span] = spans(tmp_path)
    assert span["kind"] == 1


def test_shutdown_writes_the_pending_batch(tmp_path: Path):
    traces = provider(tmp_path)
    with traces.get_tracer("t").start_as_current_span("cycle"):
        pass

    traces.shutdown()

    assert [span["name"] for span in spans(tmp_path)] == ["cycle"]


def _hex_to_base64(value: str) -> str:
    return base64.b64encode(bytes.fromhex(value)).decode()


def test_the_file_parses_back_into_a_request(tmp_path: Path):
    traces = provider(tmp_path)
    tracer = traces.get_tracer("t")
    with tracer.start_as_current_span("cycle"):
        with tracer.start_as_current_span("settle"):
            pass
    traces.shutdown()

    [line] = lines(tmp_path)
    for span in spans_of(line):
        for key in ("traceId", "spanId", "parentSpanId"):
            if key in span:
                span[key] = _hex_to_base64(span[key])
    request = json_format.ParseDict(line, ExportTraceServiceRequest())
    assert sum(len(scope.spans) for scope in request.resource_spans[0].scope_spans) == 2
