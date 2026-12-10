from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from asgi_correlation_id.context import correlation_id
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import CollectorRegistry, generate_latest

from backend.contracts.failures import RuntimeFailure
from backend.app.observability.dashboard_artifact import (
    ObservabilityDashboardArtifactDataAccessManager,
)
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.transport import DashboardTemplateResponseMessage

__all__ = ["ObservabilityInstrumentationController"]


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, str] = {
            "timestamp": datetime.fromtimestamp(
                record.created,
                tz=timezone.utc,
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = correlation_id.get(None)
        if request_id is not None:
            payload["request_id"] = request_id
        if record.exc_info is not None:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _configure_structured_logging() -> None:
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        root_logger.addHandler(logging.StreamHandler())
    formatter = _JsonLogFormatter()
    for handler in root_logger.handlers:
        handler.setFormatter(formatter)


class ObservabilityInstrumentationController:
    def __init__(
        self,
        dashboard_artifact_manager: ObservabilityDashboardArtifactDataAccessManager,
    ) -> None:
        self._dashboard_artifact_manager = dashboard_artifact_manager
        self._prometheus_registry: CollectorRegistry | None = None
        self._tracer_provider: TracerProvider | None = None

    def configure_instrumentation(
        self,
        app: FastAPI,
        configuration: BackendChessRuntimeConfiguration,
        registry: CollectorRegistry,
    ) -> None:
        _configure_structured_logging()

        endpoint = (
            f"http://127.0.0.1:{configuration.backend_port}" "/internal/otel/v1/traces"
        )
        tracer_provider = TracerProvider()
        tracer_provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint))
        )

        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=tracer_provider,
            excluded_urls=r".*/internal/otel/v1/traces(?:\?.*)?",
        )
        trace.set_tracer_provider(tracer_provider)
        self._tracer_provider = tracer_provider

        # TODO: related to component flow id(s) (ABReqId22, ABReqId54, ABReqId55): No application metric names, types, labels, or authoritative update owners are declared, so registering application metrics here would invent their semantics.
        self._prometheus_registry = registry

    def getPrometheusRegistry(self) -> CollectorRegistry:
        registry = self._prometheus_registry
        if registry is None:
            raise RuntimeError("The Prometheus registry has not been configured.")
        return registry

    def generate_metrics_exposition(self) -> bytes:
        registry = self.getPrometheusRegistry()
        return generate_latest(registry)

    def get_dashboard_template(
        self,
        request_id: str,
    ) -> DashboardTemplateResponseMessage:
        read_result = self._dashboard_artifact_manager.read_template()
        if isinstance(read_result, RuntimeFailure):
            return {
                "type": "dashboard_template.failure",
                "request_id": request_id,
                "code": read_result.failure_class,
            }

        response: DashboardTemplateResponseMessage = {
            "type": "dashboard_template.result",
            "request_id": request_id,
            "content": read_result,
        }
        return response
