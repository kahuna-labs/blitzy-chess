"""Local integration checks for UC-032 observability.

This test starts the real registered FastAPI app and its startup lifecycle,
then requests the health, readiness, and metrics routes and exercises the
registered dashboard-template WebSocket. It binds the configured local port
8000 so the real OTLP exporter can send generated HTTP spans to the registered
receiver; if another process already owns that port, the test skips rather
than disturbing it.

Bootstrap requires a FailureHandlingContract for the unrelated game-session
participant. The small test provider below exists only to satisfy that
constructor; none of its methods are called by this observability scenario.
The WebSocket check invokes the registered ASGI app directly to avoid adding a
test-only WebSocket client dependency. The correlation-log probe invokes the
production middleware with a downstream log event; it does not add request
logging to the application.
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import threading
import time
from http.client import HTTPMessage
from io import StringIO
from pathlib import Path
from typing import Literal
from urllib.request import Request, urlopen

import pytest
import uvicorn
from asgi_correlation_id.context import correlation_id
from fastapi import FastAPI, Request as FastAPIRequest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from starlette.requests import Request as StarletteRequest
from starlette.responses import Response
from starlette.types import Message, Scope

from backend.app.bootstrap import create_registered_application
from backend.app.middleware.correlation_id import CorrelationIdMiddleware
from backend.app.observability.instrumentation import _JsonLogFormatter
from backend.contracts.failures import RuntimeFailure, _FailureLogContext


_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
_DASHBOARD_TEMPLATE = (
    _REPOSITORY_ROOT / "backend/app/observability/dashboard-template.md"
)
_BACKEND_ADDRESS = "127.0.0.1"
_BACKEND_PORT = 8000


class _TestFailureHandling:
    def propagate(self, failure: RuntimeFailure) -> None:
        raise RuntimeError(failure.message)

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: _FailureLogContext,
    ) -> None:
        logging.getLogger("uc032.test.failure").error(
            failure.message,
            extra=dict(context),
        )

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["fail_operation"]:
        return "fail_operation"


def _http_get(
    path: str,
    request_id: str | None = None,
) -> tuple[int, HTTPMessage, bytes]:
    headers = {} if request_id is None else {"X-Request-ID": request_id}
    request = Request(
        f"http://{_BACKEND_ADDRESS}:{_BACKEND_PORT}{path}",
        headers=headers,
        method="GET",
    )
    with urlopen(request, timeout=5) as response:
        return response.status, response.headers, response.read()


async def _dashboard_template_asgi_request(
    app: FastAPI,
    request_id: str,
) -> list[Message]:
    events: list[Message] = [
        {"type": "websocket.connect"},
        {
            "type": "websocket.receive",
            "text": json.dumps(
                {"type": "dashboard_template.get", "request_id": request_id}
            ),
        },
        {"type": "websocket.disconnect", "code": 1000},
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return events.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    scope: Scope = {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "ws",
        "server": (_BACKEND_ADDRESS, _BACKEND_PORT),
        "client": ("127.0.0.1", 54000),
        "root_path": "",
        "path": "/ws/observability",
        "raw_path": b"/ws/observability",
        "query_string": b"",
        "headers": [],
        "subprotocols": [],
        "state": {},
        "extensions": {},
    }
    await app(scope, receive, send)
    return sent


def _verify_correlated_json_log() -> None:
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(_JsonLogFormatter())
    logger = logging.getLogger("uc032.correlation_probe")
    previous_level = logger.level
    previous_propagate = logger.propagate
    logger.setLevel(logging.WARNING)
    logger.propagate = False
    logger.addHandler(handler)

    scope = {
        "type": "http",
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/health",
        "raw_path": b"/health",
        "query_string": b"",
        "headers": [(b"x-request-id", b"uc032-correlated-log")],
        "server": (_BACKEND_ADDRESS, _BACKEND_PORT),
        "client": ("127.0.0.1", 54001),
        "asgi": {"version": "3.0", "spec_version": "2.3"},
    }
    request = StarletteRequest(scope)

    async def downstream_log(_request: FastAPIRequest) -> Response:
        logger.warning("UC-032 correlation probe")
        return Response(content=b"ok")

    try:
        response = asyncio.run(
            CorrelationIdMiddleware(FastAPI()).dispatch(request, downstream_log)
        )
        assert response.status_code == 200
        record = json.loads(output.getvalue())
        assert record["message"] == "UC-032 correlation probe"
        assert record["request_id"] == "uc032-correlated-log"
        assert correlation_id.get(None) is None
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate
        handler.close()


def test_uc032_local_observability_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _DASHBOARD_TEMPLATE.is_file()

    configured_providers: list[TracerProvider] = []
    set_tracer_provider = trace.set_tracer_provider

    def capture_tracer_provider(provider: TracerProvider) -> None:
        configured_providers.append(provider)
        set_tracer_provider(provider)

    # OpenTelemetry's process-global provider is one-shot. The application
    # passes this concrete provider to FastAPIInstrumentor, so retain it for
    # this app's flush instead of relying on a provider left by an earlier test.
    monkeypatch.setattr(trace, "set_tracer_provider", capture_tracer_provider)

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server: uvicorn.Server | None = None
    server_thread: threading.Thread | None = None
    try:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind((_BACKEND_ADDRESS, _BACKEND_PORT))
        except OSError as error:
            pytest.skip(f"Configured backend port 8000 is already in use: {error}")
        listener.listen(128)

        app = create_registered_application(
            _DASHBOARD_TEMPLATE,
            _TestFailureHandling(),
        )
        assert len(configured_providers) == 1
        tracer_provider = configured_providers[0]
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=_BACKEND_ADDRESS,
                port=_BACKEND_PORT,
                log_config=None,
                access_log=False,
            )
        )
        server_thread = threading.Thread(
            target=server.run,
            kwargs={"sockets": [listener]},
            name="uc032-observability-uvicorn",
            daemon=True,
        )
        server_thread.start()
        deadline = time.monotonic() + 15
        while not server.started and server_thread.is_alive():
            if time.monotonic() >= deadline:
                pytest.fail("The registered backend did not complete startup.")
            time.sleep(0.02)
        assert server.started

        status, headers, body = _http_get("/health", "uc032-health")
        assert status == 200
        assert json.loads(body) == {}
        assert headers["X-Request-ID"] == "uc032-health"

        status, headers, body = _http_get("/api/ready", "uc032-readiness")
        assert status == 200
        assert json.loads(body) == {"status": "ready"}
        assert headers["X-Request-ID"] == "uc032-readiness"

        status, headers, body = _http_get("/metrics", "uc032-metrics")
        assert status == 200
        assert headers.get_content_type() == "text/plain"
        assert body.decode("utf-8") is not None

        sent = asyncio.run(
            _dashboard_template_asgi_request(app, "uc032-dashboard")
        )
        response_text = next(
            str(message.get("text", ""))
            for message in sent
            if message.get("type") == "websocket.send"
        )
        dashboard_response = json.loads(response_text)
        assert dashboard_response == {
            "type": "dashboard_template.result",
            "request_id": "uc032-dashboard",
            "content": _DASHBOARD_TEMPLATE.read_text(encoding="utf-8"),
        }

        force_flush = getattr(tracer_provider, "force_flush")
        assert force_flush(timeout_millis=5000)
        trace_receiver = next(
            getattr(route, "endpoint").__self__
            for route in app.routes
            if getattr(route, "path", None) == "/internal/otel/v1/traces"
        )
        exported_spans = trace_receiver._trace_buffer._spans
        assert exported_spans
        assert not any(
            "/internal/otel/v1/traces" in span.name
            for span in exported_spans
        )

        _verify_correlated_json_log()
    finally:
        if server is not None:
            server.should_exit = True
            if server_thread is not None:
                server_thread.join(timeout=10)
                assert not server_thread.is_alive()
            if configured_providers:
                configured_providers[-1].shutdown()
        listener.close()
