from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import replace
from pathlib import Path
from urllib.request import Request, urlopen

import chess
import pytest
import uvicorn
from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from backend.app.bootstrap import create_development_process
from backend.app.runtime_failure_handler import RuntimeFailureHandler
from backend.app.config import SharedRuntimeConfig
from backend.configuration import BackendChessRuntimeConfiguration
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.persistence import LocalFilesystemArtifactFileBlobStore


_ROOT = Path(__file__).resolve().parents[1]


def _start_server(
    app: FastAPI,
    listener: socket.socket,
) -> tuple[uvicorn.Server, threading.Thread, str]:
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="error",
        )
    )
    thread = threading.Thread(
        target=lambda: server.run(sockets=[listener]),
        daemon=True,
    )
    thread.start()

    deadline = time.monotonic() + 5
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError("Uvicorn stopped before completing startup.")
        if time.monotonic() >= deadline:
            server.should_exit = True
            thread.join(timeout=2)
            raise TimeoutError("Uvicorn did not complete startup in time.")
        time.sleep(0.02)

    servers = server.servers
    if not servers or not servers[0].sockets:
        raise RuntimeError("Uvicorn started without a listening socket.")
    socket = servers[0].sockets[0]
    return server, thread, f"http://127.0.0.1:{socket.getsockname()[1]}"


def _close_test_search_resources(
    runtime_dependencies: AISearchRuntimeDependenciesDataAccessManager,
) -> None:
    if runtime_dependencies._opening_book_reader is not None:
        runtime_dependencies._opening_book_reader.close()
    for tablebase in runtime_dependencies._syzygy_tablebases or ():
        tablebase.close()


def test_uc031_polyglot_resources_and_optional_syzygy_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Use the real configured book and empty optional tablebase directory."""
    monkeypatch.chdir(_ROOT)
    store = LocalFilesystemArtifactFileBlobStore()
    config = SharedRuntimeConfig(store)
    manager = AISearchRuntimeDependenciesDataAccessManager(config, store)
    engine = manager.ai_search_engine
    transposition_table = engine._transposition_table
    resources = None
    try:
        manager.initializeResources()
        resources = manager.get_initialized_resources()

        assert engine._transposition_table is transposition_table
        assert len(transposition_table) <= 1 << 20
        assert engine._transposition_table_bytes() <= 256 * 1024 * 1024

        initial_moves = {
            entry.move.uci()
            for entry in resources.opening_book_reader.find_all(chess.Board())
        }
        assert {"e2e4", "d2d4"}.issubset(initial_moves)
        assert resources.syzygy_tablebases == ()
    finally:
        _close_test_search_resources(manager)


def test_uc031_readiness_and_initial_load_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise FastAPI lifespan and HTTP boundaries through real Uvicorn."""
    monkeypatch.chdir(_ROOT)
    # This test-only socket avoids app ports; map the already validated config's
    # backend port to the same socket so the actual OTLP exporter stays local.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    test_port = listener.getsockname()[1]
    original_load = SharedRuntimeConfig.load_and_validate

    def load_test_configuration(
        configuration: SharedRuntimeConfig,
    ) -> BackendChessRuntimeConfiguration:
        validated = original_load(configuration)
        return replace(validated, backend_port=test_port)

    monkeypatch.setattr(
        SharedRuntimeConfig,
        "load_and_validate",
        load_test_configuration,
    )
    server: uvicorn.Server | None = None
    thread: threading.Thread | None = None
    runtime_dependencies: AISearchRuntimeDependenciesDataAccessManager | None = None
    original_initialize_resources = (
        AISearchRuntimeDependenciesDataAccessManager.initializeResources
    )

    def capture_runtime_dependencies(
        manager: AISearchRuntimeDependenciesDataAccessManager,
    ) -> None:
        nonlocal runtime_dependencies
        runtime_dependencies = manager
        original_initialize_resources(manager)

    monkeypatch.setattr(
        AISearchRuntimeDependenciesDataAccessManager,
        "initializeResources",
        capture_runtime_dependencies,
    )
    try:
        process = create_development_process(
            _ROOT / "backend/resources/observability-dashboard-template.json",
            RuntimeFailureHandler(),
        )
        registration_host = process._runtime_registration_host
        assert registration_host is not None
        server, thread, address = _start_server(registration_host.app, listener)
        assert runtime_dependencies is not None
        startup_resources = runtime_dependencies.get_initialized_resources()
        assert startup_resources.opening_book_reader is not None
        assert startup_resources.syzygy_tablebases == ()

        with urlopen(f"{address}/api/ready", timeout=2) as response:
            assert response.status == 200
            assert json.loads(response.read()) == {"status": "ready"}
            assert response.headers.get("X-Request-ID")

        request = Request(
            f"{address}/api/initial-load",
            headers={"X-Request-ID": "uc031-initial-load"},
        )
        with urlopen(request, timeout=2) as response:
            assert response.status == 200
            assert json.loads(response.read()) == {"status": "ready"}
            assert response.headers.get("X-Request-ID") == "uc031-initial-load"

        provider = trace.get_tracer_provider()
        assert isinstance(provider, TracerProvider)
        assert provider.force_flush(timeout_millis=5000)
        provider.shutdown()
    finally:
        if server is not None and thread is not None:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive(), "Uvicorn test process did not stop."
        listener.close()
        if runtime_dependencies is not None:
            _close_test_search_resources(runtime_dependencies)
