from __future__ import annotations

from pathlib import Path

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from ggge_ai_2.telemetry.otlp_file import OtlpJsonFileExporter

SERVICE_NAME = "ggge-ai-agent"


def tracer_provider(
    path: Path, run_id: str, commit: str, stage: str, otlp_endpoint: str | None = None
) -> TracerProvider:
    """Make a provider that writes the spans to the file, and also sends them to the OTLP gRPC
    endpoint (for example 'localhost:4317') when one is given."""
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
    if otlp_endpoint is not None:
        exporter = OTLPSpanExporter(endpoint=otlp_endpoint, insecure=True)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def start_tracing(
    path: Path, run_id: str, commit: str, stage: str, otlp_endpoint: str | None = None
) -> TracerProvider:
    """Set the provider of the run as the global provider. Call it once in a process."""
    provider = tracer_provider(path, run_id, commit, stage, otlp_endpoint)
    trace.set_tracer_provider(provider)
    return provider
