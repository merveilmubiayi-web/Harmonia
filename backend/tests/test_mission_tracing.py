"""Tests de traçage mission : confidentialité, échantillonnage et conservation des erreurs."""

import logging

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Status, StatusCode

from app.reliability.telemetry import MissionTraceProcessor


def _span(provider, name, *, parent=None, error=False, attributes=None):
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span(name) as span:
        for key, value in (attributes or {}).items():
            span.set_attribute(key, value)
        if error:
            span.set_status(Status(StatusCode.ERROR))


def test_successful_trace_is_sampled_and_error_trace_is_always_kept(caplog):
    caplog.set_level(logging.INFO, logger="harmonia.tracing")
    processor = MissionTraceProcessor(sample_rate=0.0)
    provider = TracerProvider()
    provider.add_span_processor(processor)
    tracer = provider.get_tracer("test")

    with tracer.start_as_current_span("mission.run"):
        with tracer.start_as_current_span("agent.call"):
            pass
    assert "harmonia.trace" not in caplog.text

    with tracer.start_as_current_span("mission.run"):
        with tracer.start_as_current_span("llm.call") as span:
            span.set_status(Status(StatusCode.ERROR))
    assert "harmonia.trace" in caplog.text
    assert '"sampled_reason":"error"' in caplog.text
    provider.shutdown()


def test_trace_logs_only_allowlisted_non_sensitive_attributes(caplog):
    caplog.set_level(logging.INFO, logger="harmonia.tracing")
    processor = MissionTraceProcessor(sample_rate=1.0)
    provider = TracerProvider()
    provider.add_span_processor(processor)
    tracer = provider.get_tracer("test")

    with tracer.start_as_current_span("mission.run") as span:
        span.set_attribute("mission.id", "mission-123")
        span.set_attribute("model", "small-model")
        span.set_attribute("prompt", "private user content")
        span.set_attribute("api_key", "must-never-appear")

    assert "mission-123" in caplog.text
    assert "small-model" in caplog.text
    assert "private user content" not in caplog.text
    assert "must-never-appear" not in caplog.text
    provider.shutdown()


def test_processor_never_requires_an_otlp_endpoint():
    processor = MissionTraceProcessor(sample_rate=0.2, otlp_exporter=None)
    assert processor.force_flush() is True
    processor.shutdown()
