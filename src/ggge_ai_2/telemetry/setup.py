from __future__ import annotations

from pathlib import Path

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from ggge_ai_2.telemetry.otlp_file import OtlpJsonFileExporter

SERVICE_NAME = "ggge-ai-agent"


def tracer_provider(path: Path, run_id: str, commit: str, stage: str) -> TracerProvider:
    resource = Resource.create(
        {
            "service.name": SERVICE_NAME,
            "run.id": run_id,
            "git.commit": commit,
            "stage.id": stage,
        }
    )
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(OtlpJsonFileExporter(path)))
    return provider


def start_tracing(path: Path, run_id: str, commit: str, stage: str) -> TracerProvider:
    """Set the provider of the run as the global provider. Call it once in a process."""
    provider = tracer_provider(path, run_id, commit, stage)
    trace.set_tracer_provider(provider)
    return provider
