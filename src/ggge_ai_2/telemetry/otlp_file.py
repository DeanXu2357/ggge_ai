from __future__ import annotations

import base64
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from google.protobuf import json_format
from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

_ID_KEYS = ("traceId", "spanId", "parentSpanId")


class OtlpJsonFileExporter(SpanExporter):
    """Append each batch to a file as one line of an OTLP JSON 'ExportTraceServiceRequest'."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        request = json_format.MessageToDict(encode_spans(spans), use_integers_for_enums=True)
        for resource in request.get("resourceSpans", []):
            for scope in resource.get("scopeSpans", []):
                for span in scope.get("spans", []):
                    _to_hex(span)
                    for link in span.get("links", []):
                        _to_hex(link)
        try:
            with self.path.open("a", encoding="utf-8") as out:
                out.write(json.dumps(request, ensure_ascii=False) + "\n")
        except OSError:
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        pass


def _to_hex(item: dict[str, Any]) -> None:
    # The protobuf JSON mapping gives bytes in base64, and OTLP JSON wants the IDs in hex.
    for key in _ID_KEYS:
        if key in item:
            item[key] = base64.b64decode(item[key]).hex()
