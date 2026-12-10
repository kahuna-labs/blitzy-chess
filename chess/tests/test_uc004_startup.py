from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
import urllib.request
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from traceback import format_exc
from typing import Any, Literal, cast
from uuid import UUID

import chess
import uvicorn
import websockets
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
from starlette.routing import WebSocketRoute
from websockets.asyncio.client import ClientConnection

from backend.app.bootstrap import create_registered_application
from backend.app.game_session import AuthoritativeGameSessionController
from backend.contracts.failures import RuntimeFailure, _FailureLogContext
from backend.models import AiDifficultyTier, AiSearchLimits


class _TestFailureHandling:
    """Satisfy app composition; no required success path invokes failure policy."""

    def propagate(self, failure: RuntimeFailure) -> None:
        raise RuntimeError(failure.message)

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: _FailureLogContext,
    ) -> None:
        del failure, context

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]:
        del failure
        return "fail_operation"


@contextmanager
def _serve_registered_app(application: FastAPI) -> Iterator[str]:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]

    server = uvicorn.Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=port,
            log_level="error",
            log_config=None,
            lifespan="on",
        )
    )
    thread = threading.Thread(
        target=lambda: server.run(sockets=[listener]),
        name="uc004-startup-test-server",
        daemon=True,
    )
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.025)
        assert server.started, "The registered application did not finish startup."
        yield f"ws://127.0.0.1:{port}/ws/game"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        assert not thread.is_alive(), "The test server did not shut down."


@asynccontextmanager
async def _game_socket(uri: str) -> AsyncIterator[ClientConnection]:
    async with websockets.connect(uri, open_timeout=5, close_timeout=3) as connection:
        yield connection


async def _receive(connection: ClientConnection) -> dict[str, object]:
    message = json.loads(await asyncio.wait_for(connection.recv(), timeout=12))
    assert isinstance(message, dict)
    return message


def _game_session_controller(
    application: FastAPI,
) -> AuthoritativeGameSessionController:
    route = next(
        route
        for route in application.routes
        if isinstance(route, WebSocketRoute) and route.path == "/ws/game"
    )
    endpoint = cast(Any, route.endpoint).__self__
    controller = endpoint._session_controller
    assert isinstance(controller, AuthoritativeGameSessionController)
    return controller


def test_uc004_ai_game_startup_and_response_flow_startup() -> None:
    """Exercise tier startup and a complete human-to-AI turn over /ws/game."""

    context = get_context("spawn")
    parent, child = context.Pipe(duplex=False)
    process = context.Process(
        target=_run_in_isolated_process,
        args=(child,),
        name="uc004-startup-test-process",
    )
    process.start()
    child.close()
    try:
        process.join(timeout=35)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)
            raise AssertionError("The UC-004 application check timed out.")

        assert parent.poll(timeout=2), "The isolated app check returned no result."
        result = parent.recv()
        assert process.exitcode == 0, result
        assert result == "", result
    finally:
        parent.close()


def _run_in_isolated_process(channel: Connection) -> None:
    """Keep app-global OpenTelemetry providers inside a disposable test process."""
    try:
        _run_registered_application_flow()
    except BaseException:
        channel.send(format_exc())
    else:
        channel.send("")
    finally:
        channel.close()


def _run_registered_application_flow() -> None:
    """Run only this criterion against the registered application and real book."""
    application = create_registered_application(
        Path("documentation/documentation.md"),
        _TestFailureHandling(),
    )
    # The application installs a process-wide exporter fixed to port 8000.
    # Tracing is outside UC-004, so disable only its middleware in this isolated
    # test process and shut down its empty processor after the real game flow.
    FastAPIInstrumentor.uninstrument_app(application)
    controller = _game_session_controller(application)
    expected_limits = {
        "easy": AiSearchLimits(depth=4, time_budget_seconds=3),
        "medium": AiSearchLimits(depth=6, time_budget_seconds=8),
        "hard": AiSearchLimits(depth=8, time_budget_seconds=15),
    }

    async def exercise_flow(uri: str) -> None:
        for tier_name, limits in expected_limits.items():
            async with _game_socket(uri) as connection:
                await connection.send(
                    json.dumps({"type": "start", "tier": tier_name})
                )
                started = await _receive(connection)
                assert started["type"] == "started"
                snapshot = started["snapshot"]
                assert isinstance(snapshot, dict)
                assert snapshot["ply"] == 0
                assert snapshot["side_to_move"] == "white"

                session_id = UUID(str(snapshot["session_id"]))
                session = controller.get_session(session_id)
                assert session is not None
                assert session.tier is AiDifficultyTier(tier_name)
                assert session.search_limits == limits

                if tier_name != "easy":
                    continue

                await connection.send(
                    json.dumps(
                        {
                            "type": "move",
                            "session_id": str(session_id),
                            "from_square": "e2",
                            "to_square": "e5",
                        }
                    )
                )
                rejected = await _receive(connection)
                assert rejected == {"type": "move_rejected"}
                assert session.ply == 0
                assert session.san_history == []

                move_requested_at = time.monotonic()
                await connection.send(
                    json.dumps(
                        {
                            "type": "move",
                            "session_id": str(session_id),
                            "from_square": "e2",
                            "to_square": "e4",
                        }
                    )
                )

                human_update = await _receive(connection)
                assert human_update["type"] == "snapshot"
                human_snapshot = human_update["snapshot"]
                assert isinstance(human_snapshot, dict)
                assert human_snapshot["ply"] == 1
                assert human_snapshot["san_history"] == ["e4"]
                assert human_snapshot["side_to_move"] == "black"

                ai_update = await _receive(connection)
                assert ai_update["type"] == "snapshot"
                ai_snapshot = ai_update["snapshot"]
                assert isinstance(ai_snapshot, dict)
                assert ai_snapshot["session_id"] == str(session_id)
                assert ai_snapshot["ply"] == 2
                assert ai_snapshot["side_to_move"] == "white"
                assert time.monotonic() - move_requested_at >= 1.50

                board = chess.Board()
                for san in ai_snapshot["san_history"]:
                    board.push_san(str(san))
                assert board.fen() == ai_snapshot["fen"]
                assert board.is_valid()

                analysis_message = await _receive(connection)
                assert analysis_message["type"] == "analysis"
                assert analysis_message["sessionId"] == str(session_id)
                assert analysis_message["ply"] == 2
                analysis = analysis_message["analysis"]
                assert isinstance(analysis, dict)
                assert "Polyglot opening book" in analysis["why"]
                assert set(analysis["evaluation"]) == {
                    "materialCp",
                    "pieceSquareCp",
                    "pawnStructureCp",
                    "kingSafetyCp",
                    "mobilityCp",
                    "totalCp",
                }

    try:
        with _serve_registered_app(application) as uri:
            http_base = uri.replace("ws://", "http://", 1).removesuffix(
                "/ws/game"
            )
            request_id = "uc004-initial-load-test"
            request = urllib.request.Request(
                f"{http_base}/api/initial-load",
                headers={"X-Request-ID": request_id, "Accept": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                assert response.status == 200
                assert response.headers["X-Request-ID"] == request_id
                assert json.loads(response.read()) == {"status": "ready"}

            asyncio.run(exercise_flow(uri))
    finally:
        tracer_provider = trace.get_tracer_provider()
        assert isinstance(tracer_provider, SdkTracerProvider)
        tracer_provider.shutdown()
