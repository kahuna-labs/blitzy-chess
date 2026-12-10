from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from starlette.requests import Request
from starlette.responses import JSONResponse

from backend.app.api.readiness import ReadinessProbeInterface
from backend.app.config import SharedRuntimeConfig
from backend.app.http.response_status import FastAPIResponseStatusAdapter
from backend.app.lifecycle import ApplicationLifecycleController
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.models import BackendReadinessState
from backend.persistence import LocalFilesystemArtifactFileBlobStore


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _make_startup_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[str, object] | None = None,
) -> tuple[
    FastAPI,
    ApplicationLifecycleController,
    AISearchRuntimeDependenciesDataAccessManager,
]:
    monkeypatch.chdir(tmp_path)
    shared_directory = tmp_path / "shared"
    shared_directory.mkdir()
    syzygy_directory = tmp_path / "backend/resources/syzygy"
    syzygy_directory.mkdir(parents=True)

    document = json.loads(
        (REPOSITORY_ROOT / "shared/config.json").read_text(encoding="utf-8")
    )
    document["BACKEND_OPENING_BOOK_PATH"] = str(
        REPOSITORY_ROOT / "backend/resources/polyglot-opening-book.bin"
    )
    document["BACKEND_SYZYGY_TABLEBASE_PATH"] = str(syzygy_directory)
    if overrides:
        document.update(overrides)
    (shared_directory / "config.json").write_text(
        json.dumps(document),
        encoding="utf-8",
    )

    file_store = LocalFilesystemArtifactFileBlobStore()
    shared_runtime_config = SharedRuntimeConfig(file_store)
    runtime_dependencies = AISearchRuntimeDependenciesDataAccessManager(
        shared_runtime_config,
        file_store,
    )
    lifecycle_controller = ApplicationLifecycleController(
        shared_runtime_config,
        runtime_dependencies,
    )
    readiness_probe = ReadinessProbeInterface(
        lifecycle_controller,
        FastAPIResponseStatusAdapter(),
    )
    application = FastAPI(lifespan=lifecycle_controller.lifespan)
    application.add_api_route("/api/ready", readiness_probe.get_readiness)
    return application, lifecycle_controller, runtime_dependencies


def _exercise_failed_lifespan(
    application: FastAPI,
) -> tuple[bool, Exception | None]:
    entered_serving_context = False

    async def run_lifespan() -> None:
        nonlocal entered_serving_context
        async with application.router.lifespan_context(application):
            entered_serving_context = True

    try:
        asyncio.run(run_lifespan())
    except Exception as error:
        return entered_serving_context, error
    return entered_serving_context, None


def _readiness_response(application: FastAPI) -> JSONResponse:
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "scheme": "http",
            "path": "/api/ready",
            "raw_path": b"/api/ready",
            "query_string": b"",
            "headers": [],
            "server": ("127.0.0.1", 8000),
            "client": ("127.0.0.1", 1),
        }
    )
    readiness_route = next(
        (
            route
            for route in application.routes
            if isinstance(route, APIRoute) and route.path == "/api/ready"
        ),
        None,
    )
    assert readiness_route is not None
    return asyncio.run(readiness_route.endpoint(request))


def _assert_failed_and_not_ready(
    application: FastAPI,
    lifecycle_controller: ApplicationLifecycleController,
    expected_failure: type[Exception],
) -> None:
    assert lifecycle_controller.getStartupStatus() is BackendReadinessState.PENDING
    pending_response = _readiness_response(application)
    assert pending_response.status_code == 503
    assert json.loads(bytes(pending_response.body)) == {"status": "pending"}

    entered_serving_context, startup_failure = _exercise_failed_lifespan(
        application
    )
    assert not entered_serving_context
    assert isinstance(startup_failure, expected_failure)

    assert lifecycle_controller.getStartupStatus() is BackendReadinessState.FAILED
    response = _readiness_response(application)
    assert response.status_code == 503
    assert json.loads(bytes(response.body)) == {"status": "failed"}


def _close_test_resources(
    runtime_dependencies: AISearchRuntimeDependenciesDataAccessManager,
) -> None:
    resources = runtime_dependencies._initialized_resources
    if resources is not None:
        resources.opening_book_reader.close()
        for tablebase in resources.syzygy_tablebases:
            tablebase.close()
    elif runtime_dependencies._opening_book_reader is not None:
        runtime_dependencies._opening_book_reader.close()


def test_invalid_required_configuration_fails_lifespan_and_readiness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, lifecycle, dependencies = _make_startup_app(
        tmp_path,
        monkeypatch,
        {"BACKEND_PORT": 8001},
    )
    try:
        _assert_failed_and_not_ready(app, lifecycle, ValueError)
        assert dependencies._initialized_resources is None
    finally:
        _close_test_resources(dependencies)


def test_missing_required_opening_book_fails_lifespan_and_readiness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing_book = tmp_path / "missing-opening-book.bin"
    app, lifecycle, dependencies = _make_startup_app(
        tmp_path,
        monkeypatch,
        {"BACKEND_OPENING_BOOK_PATH": str(missing_book)},
    )
    try:
        _assert_failed_and_not_ready(app, lifecycle, FileNotFoundError)
        assert dependencies._initialized_resources is None
    finally:
        _close_test_resources(dependencies)


def test_transposition_table_initialization_failure_fails_lifespan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, lifecycle, dependencies = _make_startup_app(tmp_path, monkeypatch)

    def fail_transposition_table_initialization() -> None:
        raise RuntimeError("injected transposition-table initialization failure")

    monkeypatch.setattr(
        dependencies,
        "initialize_transposition_table",
        fail_transposition_table_initialization,
    )
    try:
        _assert_failed_and_not_ready(app, lifecycle, RuntimeError)
        assert dependencies._initialized_resources is None
    finally:
        _close_test_resources(dependencies)


def test_unopenable_present_syzygy_file_fails_lifespan_and_readiness(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, lifecycle, dependencies = _make_startup_app(tmp_path, monkeypatch)
    syzygy_directory = Path.cwd() / "backend/resources/syzygy"
    (syzygy_directory / "KQvK.rtbw").write_bytes(b"")

    try:
        _assert_failed_and_not_ready(app, lifecycle, ValueError)
        assert dependencies._initialized_resources is None
    finally:
        _close_test_resources(dependencies)
