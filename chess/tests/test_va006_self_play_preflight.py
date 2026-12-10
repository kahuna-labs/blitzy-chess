"""Self-play configuration failures must stop before resource startup."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
from time import monotonic
from typing import Any, Literal
from uuid import uuid4

import pytest

from scripts.self_play.artifacts_data_access import SelfPlayArtifactsDataAccessManager
from scripts.self_play.failure_contracts import RuntimeFailure
from scripts.self_play.http_correlation_context import HttpCorrelationContextFactory
from scripts.self_play.http_response_outcome import HttpResponseOutcomeInterpreter
from scripts.self_play.local_file_system import LocalFileSystem
from scripts.self_play.orchestration_controller import SelfPlayOrchestrationController
from scripts.self_play.shared_runtime_config import SharedRuntimeConfig_B
from scripts.self_play.configuration import SelfPlayOrchestrationRuntimeConfiguration
from scripts.self_play.domain_models import AiDifficultyTier
from playwright.async_api import async_playwright


class _BackendLifecycleProbe:
    def __init__(self) -> None:
        self.start_calls = 0
        self.stop_calls = 0

    async def startBackendApplication(self) -> None:
        self.start_calls += 1

    async def stopBackendApplication(self) -> None:
        self.stop_calls += 1


class _FailureRecorder:
    def __init__(self) -> None:
        self.logged: list[RuntimeFailure] = []
        self.propagated: list[RuntimeFailure] = []

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: object,
    ) -> None:
        _ = context
        self.logged.append(failure)

    def propagate(self, failure: RuntimeFailure) -> None:
        self.propagated.append(failure)

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]:
        _ = failure
        return "fail_operation"


@pytest.mark.parametrize(
    "configuration_case",
    [
        "missing_file",
        "unreadable_file",
        "malformed_json",
        "missing_address",
        "null_address",
        "unsupported_tier",
        "wrong_move_delay",
    ],
)
def test_self_play_configuration_failure_precedes_backend_and_artifacts(
    configuration_case: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository_config = Path(__file__).resolve().parents[1] / "shared/config.json"
    configuration: dict[str, Any] = json.loads(repository_config.read_text())
    shared_directory = tmp_path / "shared"
    shared_directory.mkdir()
    config_path = shared_directory / "config.json"

    if configuration_case == "unreadable_file":
        config_path.mkdir()
    elif configuration_case == "malformed_json":
        config_path.write_text("{", encoding="utf-8")
    elif configuration_case != "missing_file":
        configuration["SELF_PLAY_APPLICATION_ADDRESS"] = "http://fixture.invalid"
        if configuration_case == "missing_address":
            del configuration["SELF_PLAY_APPLICATION_ADDRESS"]
        elif configuration_case == "null_address":
            configuration["SELF_PLAY_APPLICATION_ADDRESS"] = None
        elif configuration_case == "unsupported_tier":
            configuration["SELF_PLAY_AI_TIER"] = "expert"
        elif configuration_case == "wrong_move_delay":
            configuration["SELF_PLAY_MOVE_DELAY_MS"] = 1000
        else:
            raise AssertionError(f"Unhandled fixture: {configuration_case}")
        config_path.write_text(json.dumps(configuration), encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    file_system = LocalFileSystem()
    backend = _BackendLifecycleProbe()
    failures = _FailureRecorder()
    transcript_path = tmp_path / "requested-transcript.txt"
    controller = SelfPlayOrchestrationController(
        SharedRuntimeConfig_B(file_system),
        backend,
        HttpCorrelationContextFactory(),
        HttpResponseOutcomeInterpreter(),
        SelfPlayArtifactsDataAccessManager(file_system),
        failures,
    )

    asyncio.run(controller.run(transcript_path))

    assert backend.start_calls == 0
    assert backend.stop_calls == 0
    assert len(failures.logged) == len(failures.propagated) == 1
    assert failures.logged[0]["operation"] == "configuration"
    assert not transcript_path.exists()
    assert not (tmp_path / "backend/games").exists()
    assert "Self-play completed:" not in capsys.readouterr().out


def test_self_play_transcript_uses_declared_evaluation_fields_and_order(
    tmp_path: Path,
) -> None:
    file_system = LocalFileSystem()
    controller = SelfPlayOrchestrationController(
        SharedRuntimeConfig_B(file_system),
        _BackendLifecycleProbe(),
        HttpCorrelationContextFactory(),
        HttpResponseOutcomeInterpreter(),
        SelfPlayArtifactsDataAccessManager(file_system),
        _FailureRecorder(),
    )
    session_id = str(uuid4())
    controller._run_started_at = monotonic() - 10.2
    controller.collectAnalysisFrame(
        json.dumps(
            {
                "type": "snapshot",
                "snapshot": {
                    "session_id": session_id,
                    "ply": 1,
                    "status": {"kind": "checkmate"},
                },
            }
        )
    )
    controller.handleConfirmedPlyObservation(session_id, 1)
    controller.collectAnalysisFrame(
        json.dumps(
            {
                "type": "analysis",
                "sessionId": session_id,
                "ply": 1,
                "analysis": {
                    "why": "e4 — controls the center",
                    "evaluation": {
                        "materialCp": 11,
                        "pieceSquareCp": 22,
                        "pawnStructureCp": 33,
                        "kingSafetyCp": 44,
                        "mobilityCp": 55,
                        "totalCp": 165,
                    },
                    "alternatives": [
                        {
                            "move": {"fromSquare": "e2", "toSquare": "e4"},
                            "scoreCp": 30,
                        },
                        {
                            "move": {"fromSquare": "d2", "toSquare": "d4"},
                            "scoreCp": 20,
                        },
                        {
                            "move": {"fromSquare": "g1", "toSquare": "f3"},
                            "scoreCp": 10,
                        },
                    ],
                },
            }
        )
    )

    destination = tmp_path / "transcripts" / "self_play.txt"
    destination.parent.mkdir()
    asyncio.run(controller.assembleAndWriteTranscript(destination))

    transcript = destination.read_text(encoding="utf-8")
    assert "00:00 Self-play" in transcript
    assert "[00:10] e4 — controls the center" in transcript
    assert (
        "material_cp=11, piece_square_cp=22, pawn_structure_cp=33, "
        "king_safety_cp=44, mobility_cp=55, total_cp=165"
    ) in transcript
    assert transcript.index("1. e2e4") < transcript.index("2. d2d4")
    assert transcript.index("2. d2d4") < transcript.index("3. g1f3")


def test_self_play_advancement_waits_five_seconds_from_dom_observation() -> None:
    async def exercise() -> None:
        file_system = LocalFileSystem()
        controller = SelfPlayOrchestrationController(
            SharedRuntimeConfig_B(file_system),
            _BackendLifecycleProbe(),
            HttpCorrelationContextFactory(),
            HttpResponseOutcomeInterpreter(),
            SelfPlayArtifactsDataAccessManager(file_system),
            _FailureRecorder(),
        )
        controller._configuration = SelfPlayOrchestrationRuntimeConfiguration(
            application_address="http://fixture.invalid",
            ai_tier=AiDifficultyTier.EASY,
            move_delay_ms=5000,
        )
        controller._readiness_succeeded = True
        controller._view_ready = True
        controller._analysis_listener_ready = True
        controller._capture_active = True
        session_id = str(uuid4())
        controller.handleConfirmedPlyObservation(session_id, 7)
        observation_time = controller._visible_since[(session_id, 7)]
        controller.releasePlaybackGate()

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                page = await browser.new_page()
                controller._page = page
                await page.evaluate(
                    "window.__chessSelfPlay = {advance: (session_id, confirmed_ply) => {"
                    "window.advanceObservation = {session_id, confirmed_ply, at: performance.now()};"
                    "}};"
                )
                await controller.advanceAfterVisibleDelay(session_id, 7)
                bridge_call = await page.evaluate("window.advanceObservation")
                assert bridge_call == {
                    "session_id": session_id,
                    "confirmed_ply": 7,
                    "at": bridge_call["at"],
                }
                assert monotonic() - observation_time >= 5.0
            finally:
                controller._page = None
                await browser.close()

    asyncio.run(exercise())


def test_self_play_finalizes_converts_and_writes_required_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    async def exercise() -> Path:
        file_system = LocalFileSystem()
        controller = SelfPlayOrchestrationController(
            SharedRuntimeConfig_B(file_system),
            _BackendLifecycleProbe(),
            HttpCorrelationContextFactory(),
            HttpResponseOutcomeInterpreter(),
            SelfPlayArtifactsDataAccessManager(file_system),
            _FailureRecorder(),
        )
        session_id = str(uuid4())
        controller._run_started_at = monotonic() - 10.2
        controller.collectAnalysisFrame(
            json.dumps(
                {
                    "type": "snapshot",
                    "snapshot": {
                        "session_id": session_id,
                        "ply": 1,
                        "status": {"kind": "checkmate"},
                    },
                }
            )
        )
        controller.handleConfirmedPlyObservation(session_id, 1)
        controller.collectAnalysisFrame(
            json.dumps(
                {
                    "type": "analysis",
                    "sessionId": session_id,
                    "ply": 1,
                    "analysis": {
                        "why": "e4 controls the center",
                        "evaluation": {
                            "materialCp": 1,
                            "pieceSquareCp": 2,
                            "pawnStructureCp": 3,
                            "kingSafetyCp": 4,
                            "mobilityCp": 5,
                            "totalCp": 15,
                        },
                        "alternatives": [
                            {
                                "move": {"fromSquare": "e2", "toSquare": "e4"},
                                "scoreCp": 15,
                            }
                        ],
                    },
                }
            )
        )
        controller._terminal_snapshot_key = (session_id, 1)

        recording_directory = tmp_path / "recording"
        recording_directory.mkdir()
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            context = await browser.new_context(
                viewport={"width": 1280, "height": 720},
                record_video_dir=str(recording_directory),
            )
            try:
                page = await context.new_page()
                controller._page = page
                controller._context = context
                controller._capture_active = True
                await page.set_content(
                    "<html><body style='background:#222;color:white'>"
                    "Confirmed self-play recording</body></html>"
                )
                await asyncio.sleep(0.5)

                converted_video = await controller.finalizeCaptureAndConvertVideo(
                    page,
                    context,
                )
                video_destination = await controller.writeVideoArtifact(
                    converted_video
                )
                transcript_destination = tmp_path / "transcript.txt"
                await controller.assembleAndWriteTranscript(transcript_destination)
                await controller.verifyCompletionAndReportSuccess()
                assert controller._run_outcome == "succeeded"
                assert video_destination.parent == Path("backend/games")
                return tmp_path / video_destination
            finally:
                controller._page = None
                controller._context = None
                await context.close()
                await browser.close()

    video_path = asyncio.run(exercise())
    assert re.fullmatch(r"self_play_\d{8}_\d{6}\.mp4", video_path.name)
    video_bytes = video_path.read_bytes()
    assert len(video_bytes) > 8 and video_bytes[4:8] == b"ftyp"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video_path), "-f", "null", "-"],
        check=True,
        capture_output=True,
        timeout=10,
    )
    transcript = (tmp_path / "transcript.txt").read_text(encoding="utf-8")
    assert "00:00 Self-play" in transcript
    assert "e4 controls the center" in transcript
    assert "total_cp=15" in transcript
    assert "Self-play completed:" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("status_code", "response_body", "expected_operation"),
    [
        (503, b'{"status":"pending"}', "readiness_status"),
        (503, b'{"status":"failed"}', "readiness_status"),
        (200, b"{", "readiness_body"),
        (200, b'{"status":"ready","extra":true}', "readiness_body"),
    ],
)
def test_self_play_readiness_failures_stop_before_browser_or_artifacts(
    status_code: int,
    response_body: bytes,
    expected_operation: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class ReadinessHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(status_code)
            self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            self.wfile.write(response_body)

        def log_message(self, format: str, *args: Any) -> None:
            _ = format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), ReadinessHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    try:
        _run_readiness_failure(
            f"http://127.0.0.1:{server.server_port}",
            tmp_path,
            monkeypatch,
            expected_operation,
            capsys,
        )
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)
        assert not server_thread.is_alive()


def test_self_play_readiness_transport_failure_stops_owned_backend(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reservation = socket.socket()
    reservation.bind(("127.0.0.1", 0))
    port = reservation.getsockname()[1]
    reservation.close()
    _run_readiness_failure(
        f"http://127.0.0.1:{port}",
        tmp_path,
        monkeypatch,
        "readiness_transport",
        capsys,
    )


def test_self_play_missing_view_marker_fails_and_closes_browser_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class MissingViewHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/api/ready":
                status_code = 200
                response_body = b'{"status":"ready"}'
                content_type = "application/json"
            else:
                status_code = 200
                response_body = b"<!doctype html><title>Missing self-play view</title>"
                content_type = "text/html"
            self.send_response(status_code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            self.wfile.write(response_body)

        def log_message(self, format: str, *args: Any) -> None:
            _ = format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), MissingViewHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    try:
        _run_readiness_failure(
            f"http://127.0.0.1:{server.server_port}",
            tmp_path,
            monkeypatch,
            "view_wait",
            capsys,
        )
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)
        assert not server_thread.is_alive()


def test_self_play_view_navigation_failure_shuts_down_started_resources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FailedNavigationHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/api/ready":
                response_body = b'{"status":"ready"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(response_body)))
                self.end_headers()
                self.wfile.write(response_body)
                return

            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.connection.close()

        def log_message(self, format: str, *args: Any) -> None:
            _ = format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), FailedNavigationHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    try:
        _run_readiness_failure(
            f"http://127.0.0.1:{server.server_port}",
            tmp_path,
            monkeypatch,
            "view_wait",
            capsys,
        )
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)
        assert not server_thread.is_alive()


def _run_readiness_failure(
    application_address: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    expected_operation: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repository_config = Path(__file__).resolve().parents[1] / "shared/config.json"
    configuration: dict[str, Any] = json.loads(repository_config.read_text())
    configuration["SELF_PLAY_APPLICATION_ADDRESS"] = application_address
    shared_directory = tmp_path / "shared"
    shared_directory.mkdir()
    (shared_directory / "config.json").write_text(
        json.dumps(configuration),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    file_system = LocalFileSystem()
    backend = _BackendLifecycleProbe()
    failures = _FailureRecorder()
    transcript_path = tmp_path / "transcript.txt"
    controller = SelfPlayOrchestrationController(
        SharedRuntimeConfig_B(file_system),
        backend,
        HttpCorrelationContextFactory(),
        HttpResponseOutcomeInterpreter(),
        SelfPlayArtifactsDataAccessManager(file_system),
        failures,
    )
    asyncio.run(controller.run(transcript_path))

    assert backend.start_calls == 1
    assert backend.stop_calls == 1
    assert len(failures.logged) == len(failures.propagated) == 1
    assert failures.logged[0]["operation"] == expected_operation
    assert controller._playback_gate_released is False
    assert controller._playwright is None
    assert not transcript_path.exists()
    assert not (tmp_path / "backend/games").exists()
    assert "Self-play completed:" not in capsys.readouterr().out
