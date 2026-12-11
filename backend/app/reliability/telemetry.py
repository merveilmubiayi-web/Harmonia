"""Tracing des missions ATLAS : spans OpenTelemetry et export JSON/OTLP facultatif.

Aucun prompt, message, contenu de connecteur, jeton ou secret n'est enregistré.
Les traces réussies sont échantillonnées à la fin de la mission ; les traces en
erreur sont toujours conservées, même si le taux d'échantillonnage est faible.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from typing import Iterator

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.trace import Span, Status, StatusCode

logger = logging.getLogger("harmonia.tracing")
_lock = threading.Lock()
_provider: TracerProvider | None = None
_processor: "MissionTraceProcessor | None" = None

_SAFE_ATTRIBUTES = {
    "mission.id", "correlation.id", "operation", "dependency", "provider",
    "model", "agent", "task.id", "breaker.state", "attempt", "error.type",
    "result.status", "planner.mode",
}


def _safe_attributes(span: ReadableSpan) -> dict:
    safe = {}
    for key, value in span.attributes.items():
        if key not in _SAFE_ATTRIBUTES:
            continue
        if isinstance(value, (str, int, float, bool)):
            safe[key] = str(value)[:160] if isinstance(value, str) else value
    return safe


class MissionTraceProcessor(SpanProcessor):
    """Bufferise une trace complète pour échantillonner les succès sans perdre les erreurs."""

    def __init__(self, sample_rate: float = 0.2, otlp_exporter=None) -> None:
        self.sample_rate = min(1.0, max(0.0, sample_rate))
        self.otlp_exporter = otlp_exporter
        self._traces: dict[int, list[ReadableSpan]] = {}
        self._lock = threading.Lock()

    def on_start(self, span: Span, parent_context=None) -> None:
        return None

    def on_end(self, span: ReadableSpan) -> None:
        trace_id = span.context.trace_id
        with self._lock:
            spans = self._traces.setdefault(trace_id, [])
            spans.append(span)
            is_root = span.parent is None
            if not is_root:
                return
            completed = self._traces.pop(trace_id, [])

        has_error = any(item.status.status_code is StatusCode.ERROR for item in completed)
        selected = has_error or (trace_id % 10000) < int(self.sample_rate * 10000)
        if not selected:
            return

        # Une trace en erreur est toujours conservée ; les succès suivent le taux configuré.
        for item in completed:
            payload = {
                "trace_id": format(item.context.trace_id, "032x"),
                "span_id": format(item.context.span_id, "016x"),
                "parent_span_id": format(item.parent.span_id, "016x") if item.parent else None,
                "name": item.name,
                "duration_ms": round((item.end_time - item.start_time) / 1_000_000, 2),
                "status": item.status.status_code.name.lower(),
                "attributes": _safe_attributes(item),
                "sampled_reason": "error" if has_error else "success_sample",
            }
            logger.info("harmonia.trace %s", json.dumps(payload, ensure_ascii=False, separators=(",", ":")))

        if self.otlp_exporter is not None:
            try:
                self.otlp_exporter.export(completed)
            except Exception:
                # La télémétrie ne doit jamais faire échouer une mission métier.
                logger.exception("Échec d'export OTLP des traces Harmonia")

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True

    def shutdown(self) -> None:
        if self.otlp_exporter is not None:
            try:
                self.otlp_exporter.shutdown()
            except Exception:
                logger.exception("Échec de fermeture de l'exporteur OTLP")


def _get_tracer():
    global _provider, _processor
    if _provider is None:
        with _lock:
            if _provider is None:
                exporter = None
                endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
                if endpoint:
                    try:
                        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
                        exporter = OTLPSpanExporter()
                    except Exception:
                        logger.exception("OTLP configuré mais exporteur indisponible ; export JSON Render conservé")
                try:
                    sample_rate = float(os.getenv("HARMONIA_TRACE_SAMPLE_RATE", "0.2"))
                except ValueError:
                    sample_rate = 0.2
                _processor = MissionTraceProcessor(sample_rate, exporter)
                _provider = TracerProvider(resource=Resource.create({"service.name": "harmonia-api"}))
                _provider.add_span_processor(_processor)
                trace.set_tracer_provider(_provider)
    return _provider.get_tracer("harmonia.missions", "1.0.0")


@contextmanager
def traced_span(name: str, **attributes) -> Iterator[Span]:
    """Crée un span avec liste blanche d'attributs et capture sûre des exceptions."""
    with _get_tracer().start_as_current_span(name) as current:
        for key, value in attributes.items():
            if key in _SAFE_ATTRIBUTES and value is not None:
                current.set_attribute(key, value)
        try:
            yield current
        except Exception as exc:
            current.set_attribute("error.type", type(exc).__name__)
            current.set_status(Status(StatusCode.ERROR))
            current.record_exception(exc)
            raise


@contextmanager
def mission_trace(mission_id: str) -> Iterator[Span]:
    """Racine de trace stable et corrélée à l'identifiant de mission."""
    with traced_span(
        "mission.run",
        **{"mission.id": str(mission_id), "correlation.id": str(mission_id), "operation": "mission"},
    ) as current:
        yield current
