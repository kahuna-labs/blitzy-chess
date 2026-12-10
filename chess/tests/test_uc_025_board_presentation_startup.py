"""Live-browser verification for UC-025 board presentation switching.

The local server and room operations below are test setup. They use the real
FastAPI multiplayer endpoint, room manager, authoritative chess session,
BrowserClientRuntime, React screens, and board renderers. Only the unrelated
failure-reporting dependency is supplied by a test adapter because the
registered-application factory requires it and this scenario does not exercise
failure recovery. The documented room-code generation policy is unspecified,
so the fixture supplies a deterministic valid code while creating a real
authoritative room through the ordinary `room.create` request. The test does
not substitute room membership, snapshots, moves, socket traffic, screens, or
renderers. A test-only in-memory span processor prevents the app's unrelated
OTLP exporter from sending test traces to another worktree that owns port 8000.
"""

from __future__ import annotations

import re
import json
import math
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Literal
from urllib.error import URLError
from urllib.request import urlopen

import pytest
import uvicorn
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from playwright.sync_api import WebSocket, expect, sync_playwright
from starlette.middleware.cors import CORSMiddleware

import backend.app.observability.instrumentation as backend_instrumentation
from backend.app.bootstrap import create_registered_application
from backend.app.multiplayer.room_manager import MultiplayerRoomManager
from backend.contracts.failures import RuntimeFailure, _FailureLogContext
from backend.models import SixCharacterRoomCode


REPO_ROOT = Path(__file__).resolve().parents[1]


class _TestFailureHandling:
    """Test-only required adapter; none of these methods is used by the flow."""

    def propagate(self, failure: RuntimeFailure) -> None:
        raise RuntimeError(failure.message)

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: _FailureLogContext,
    ) -> None:
        _ = failure, context

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]:
        _ = failure
        return "fail_operation"


def _port_is_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _available_port(start: int, stop: int) -> int | None:
    return next(
        (
            port
            for port in range(start, stop)
            if _port_is_available(port)
        ),
        None,
    )


def _wait_for_http(url: str, process: subprocess.Popen[bytes] | None = None) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            pytest.fail(f"Vite exited before becoming ready (code {process.returncode}).")
        try:
            with urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            time.sleep(0.2)
    pytest.fail(f"Timed out waiting for {url}.")


def _click_3d_square(
    page,
    canvas_bounds: dict[str, float],
    square: str,
    *,
    piece_height: float,
) -> None:
    """Click a square projected through ThreeDimensionalBoard's default camera."""
    camera = (6.8, 8.8, 7.2)
    camera_length = math.sqrt(sum(value * value for value in camera))
    forward = tuple(-value / camera_length for value in camera)
    right_raw = (-forward[2], 0.0, forward[0])
    right_length = math.hypot(right_raw[0], right_raw[2])
    right = tuple(value / right_length for value in right_raw)
    camera_up = (
        right[1] * forward[2] - right[2] * forward[1],
        right[2] * forward[0] - right[0] * forward[2],
        right[0] * forward[1] - right[1] * forward[0],
    )
    x = ord(square[0]) - ord("a") - 3.5
    z = 3.5 - (int(square[1]) - 1)
    point = (x, piece_height, z)
    relative = tuple(point[index] - camera[index] for index in range(3))
    view_depth = sum(relative[index] * forward[index] for index in range(3))
    tangent = math.tan(math.radians(38) / 2)
    aspect = canvas_bounds["width"] / canvas_bounds["height"]
    normalized_x = sum(relative[index] * right[index] for index in range(3)) / (
        view_depth * tangent * aspect
    )
    normalized_y = sum(relative[index] * camera_up[index] for index in range(3)) / (
        view_depth * tangent
    )
    page.mouse.click(
        canvas_bounds["x"] + (normalized_x + 1) * canvas_bounds["width"] / 2,
        canvas_bounds["y"] + (1 - normalized_y) * canvas_bounds["height"] / 2,
    )


def _start_server_and_vite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Start the real app on free local ports for this test only."""
    backend_port = _available_port(8000, 8100)
    frontend_port = 5173 if _port_is_available(5173) else None
    if backend_port is None or frontend_port is None:
        pytest.skip("No free local ports are available for the UC-025 browser test.")

    monkeypatch.setattr(
        backend_instrumentation,
        "BatchSpanProcessor",
        lambda _exporter: SimpleSpanProcessor(InMemorySpanExporter()),
    )
    monkeypatch.setattr(
        MultiplayerRoomManager,
        "_generate_room_code",
        lambda _manager: SixCharacterRoomCode("UC025A"),
    )

    application = create_registered_application(
        dashboard_template_path=tmp_path / "unused-dashboard-template",
        failure_handling=_TestFailureHandling(),
    )
    # The runtime uses the configured Vite frontend port for development
    # sockets. This test keeps that required port and points its test-only Vite
    # proxy at the real backend listener selected above.
    application = CORSMiddleware(
        application,
        allow_origins=[f"http://127.0.0.1:{frontend_port}"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    frontend_config = json.loads((REPO_ROOT / "shared/config.json").read_text())
    frontend_config["FRONTEND_WS_API_BASE"] = f"ws://127.0.0.1:{backend_port}"
    test_config_path = tmp_path / "shared-config.json"
    test_config_path.write_text(json.dumps(frontend_config))
    backend = uvicorn.Server(
        uvicorn.Config(
            application,
            host="0.0.0.0",
            port=backend_port,
            log_level="error",
        )
    )
    backend_thread = threading.Thread(target=backend.run, daemon=True)
    vite: subprocess.Popen[bytes] | None = None
    backend_thread.start()

    try:
        _wait_for_http(f"http://127.0.0.1:{backend_port}/api/initial-load")
        vite_script = """
import { createServer } from "vite";
const backend = process.env.UC025_BACKEND_URL;
const configPath = process.env.UC025_SHARED_CONFIG;
const server = await createServer({
  configFile: false,
  root: process.cwd(),
  plugins: [{
    name: "uc025-test-config",
    enforce: "pre",
    resolveId(source) {
      return source.endsWith("/shared/config.json") || source === "../../../shared/config.json"
        ? configPath
        : null;
    },
  }],
  server: {
    host: "127.0.0.1",
    port: Number(process.env.UC025_FRONTEND_PORT),
    strictPort: true,
    proxy: {
      "/api/": { target: backend },
      "/ws/": { target: backend, ws: true },
    },
  },
});
await server.listen();
process.on("SIGTERM", () => { void server.close().then(() => process.exit(0)); });
"""
        vite_environment = os.environ.copy()
        vite_environment.update(
            {
                "UC025_BACKEND_URL": f"http://127.0.0.1:{backend_port}",
                "UC025_FRONTEND_PORT": str(frontend_port),
                "UC025_SHARED_CONFIG": str(test_config_path),
            }
        )
        vite = subprocess.Popen(
            ["node", "--input-type=module", "-e", vite_script],
            cwd=REPO_ROOT / "frontend",
            env=vite_environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
        )
        _wait_for_http(f"http://127.0.0.1:{frontend_port}/", vite)
        return backend, backend_thread, vite, backend_port, frontend_port
    except BaseException:
        if vite is not None:
            vite.terminate()
            vite.wait(timeout=10)
        backend.should_exit = True
        backend_thread.join(timeout=10)
        if backend_thread.is_alive():
            backend.force_exit = True
            backend_thread.join(timeout=5)
        raise


def _stop_server_and_vite(backend, backend_thread, vite) -> None:
    vite.terminate()
    try:
        vite.wait(timeout=10)
    except subprocess.TimeoutExpired:
        vite.kill()
        vite.wait(timeout=5)

    backend.should_exit = True
    backend_thread.join(timeout=10)
    if backend_thread.is_alive():
        backend.force_exit = True
        backend_thread.join(timeout=5)
    assert not backend_thread.is_alive(), "The test backend did not stop cleanly."


def test_uc_025_multiplayer_renderer_switch_preserves_confirmed_state_startup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend, backend_thread, vite, backend_port, frontend_port = (
        _start_server_and_vite(tmp_path, monkeypatch)
    )
    frontend_url = f"http://127.0.0.1:{frontend_port}"
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader"],
            )
            try:
                creator = browser.new_page()
                joiner = browser.new_page()
                creator_sockets: list[WebSocket] = []
                creator_websocket_urls: list[str] = []
                creator_sent_frames: list[str | bytes] = []
                creator_received_frames: list[str | bytes] = []
                creator_socket_closes: list[bool] = []
                creator_page_errors: list[str] = []

                def observe_creator_socket(websocket: WebSocket) -> None:
                    creator_websocket_urls.append(websocket.url)
                    if websocket.url != f"ws://localhost:{frontend_port}/ws/multiplayer":
                        return
                    creator_sockets.append(websocket)
                    websocket.on(
                        "framesent",
                        lambda payload: creator_sent_frames.append(payload),
                    )
                    websocket.on(
                        "framereceived",
                        lambda payload: creator_received_frames.append(payload),
                    )
                    websocket.on(
                        "close",
                        lambda _websocket: creator_socket_closes.append(True),
                    )

                creator.on("websocket", observe_creator_socket)
                creator.on("pageerror", lambda error: creator_page_errors.append(str(error)))
                creator.goto(f"{frontend_url}/online")
                create_button = creator.get_by_role("button", name="Create room")
                expect(create_button).to_be_enabled(timeout=15000)
                assert len(creator_sockets) == 1, (
                    f"Expected the route runtime to use the test backend; got "
                    f"{creator_websocket_urls}"
                )
                create_button.click()
                try:
                    expect(creator.locator("output")).to_be_visible(timeout=10000)
                except AssertionError as failure:
                    raise AssertionError(
                        "The actual room endpoint did not return room.created; "
                        f"sent={creator_sent_frames!r}, "
                        f"received={creator_received_frames!r}, "
                        f"page_errors={creator_page_errors!r}, "
                        f"body={creator.locator('body').inner_text()[:800]!r}"
                    ) from failure
                room_code = creator.locator("output").inner_text().strip()
                assert re.fullmatch(r"[A-Z0-9]{6}", room_code)

                joiner.goto(f"{frontend_url}/online")
                joiner.get_by_label("Join with a room code").fill(room_code)
                joiner.get_by_role("button", name="Join room").click()
                joiner.wait_for_url("**/multiplayer", timeout=15000)
                expect(joiner.locator(".board-2d")).to_be_visible(timeout=15000)

                # The creator stays on the same App/runtime while its route changes.
                # This is test setup because the lobby has no creator-side navigation control.
                creator.evaluate(
                    """() => {
                      window.history.pushState({}, "", "/multiplayer");
                      window.dispatchEvent(new PopStateEvent("popstate"));
                    }"""
                )
                creator.wait_for_url("**/multiplayer", timeout=10000)
                expect(creator.locator(".board-2d")).to_be_visible(timeout=15000)

                controls = creator.get_by_role("group", name="Board presentation")
                button_2d = controls.get_by_role("button", name="2D board")
                button_3d = controls.get_by_role("button", name="3D board")
                button_3d.click()
                expect(button_3d).to_have_attribute("aria-pressed", "true")
                expect(button_2d).to_have_attribute("aria-pressed", "false")
                canvas = creator.locator(".board-3d__scene canvas")
                expect(canvas).to_be_visible(timeout=15000)
                game_status = creator.locator(
                    'section[aria-label="Game status"] .game-panel__value'
                )
                expect(game_status).to_have_text("White to move", timeout=10000)
                # The real 3D renderer initializes its camera after Canvas
                # mounts; UC-029 uses this interval before projecting clicks.
                creator.wait_for_timeout(700)

                # A real 3D selection/destination intent travels through the
                # multiplayer screen and authoritative endpoint before it can
                # appear in either client's SAN history.
                canvas_bounds = canvas.bounding_box()
                assert canvas_bounds is not None
                projected_canvas_bounds: dict[str, float] = {
                    "x": canvas_bounds["x"],
                    "y": canvas_bounds["y"],
                    "width": canvas_bounds["width"],
                    "height": canvas_bounds["height"],
                }
                sent_count_before_move = len(creator_sent_frames)
                _click_3d_square(
                    creator, projected_canvas_bounds, "e2", piece_height=0.35
                )
                _click_3d_square(
                    creator, projected_canvas_bounds, "e4", piece_height=0.02
                )
                expect(creator.locator('.move-history td[aria-label="White move"]')).to_have_text(
                    "e4",
                    timeout=10000,
                )
                expect(joiner.locator('.move-history td[aria-label="White move"]')).to_have_text(
                    "e4",
                    timeout=10000,
                )
                assert len(creator_sent_frames) > sent_count_before_move

                expect(game_status).to_have_text("Black to move", timeout=10000)
                history_before = creator.locator(".move-history").inner_text()
                status_before = game_status.inner_text()

                # Return to 2D with a non-empty server-confirmed history.
                button_2d.click()
                expect(button_2d).to_have_attribute("aria-pressed", "true")
                expect(button_3d).to_have_attribute("aria-pressed", "false")
                expect(creator.locator('[data-square="e4"]')).to_be_visible()
                assert creator.locator(".move-history").inner_text() == history_before
                assert game_status.inner_text() == status_before

                # Switch back to 3D, then verify camera input remains presentation-only.
                button_3d.click()
                expect(button_3d).to_have_attribute("aria-pressed", "true")
                expect(button_2d).to_have_attribute("aria-pressed", "false")
                expect(canvas).to_be_visible(timeout=15000)
                sent_count_before_camera = len(creator_sent_frames)

                # An OrbitControls drag changes the camera and sends no room move frame.
                bounds = canvas.bounding_box()
                assert bounds is not None
                x_center = bounds["x"] + bounds["width"] / 2
                y_center = bounds["y"] + bounds["height"] / 2
                creator.mouse.move(x_center, y_center)
                creator.mouse.down()
                creator.mouse.move(x_center + 90, y_center + 35, steps=6)
                creator.mouse.up()
                assert len(creator_sent_frames) == sent_count_before_camera
                assert len(creator_sockets) == 1
                assert creator_socket_closes == []
                assert creator.locator(".move-history").inner_text() == history_before
                assert game_status.inner_text() == status_before

                button_2d.click()
                expect(button_2d).to_have_attribute("aria-pressed", "true")
                expect(button_3d).to_have_attribute("aria-pressed", "false")
                expect(creator.locator('[data-square="e4"]')).to_be_visible()
                assert creator.locator(".move-history").inner_text() == history_before
                assert game_status.inner_text() == status_before
                assert creator_socket_closes == []
            finally:
                browser.close()
    finally:
        _stop_server_and_vite(backend, backend_thread, vite)


def test_browser_route_gates_and_session_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    backend, backend_thread, vite, _backend_port, frontend_port = (
        _start_server_and_vite(tmp_path, monkeypatch)
    )
    frontend_url = f"http://127.0.0.1:{frontend_port}"

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader"],
            )
            try:
                page = browser.new_page()
                initial_load_count = 0

                def respond_to_initial_load(route) -> None:
                    nonlocal initial_load_count
                    initial_load_count += 1
                    request_id = route.request.headers.get("x-request-id")
                    assert request_id is not None
                    body = (
                        "not-json"
                        if initial_load_count == 1
                        else '{"status":"ready"}'
                    )
                    route.fulfill(
                        status=200,
                        headers={
                            "Content-Type": "application/json",
                            "X-Request-ID": request_id,
                        },
                        body=body,
                    )

                page.route("**/api/initial-load", respond_to_initial_load)

                # A deep link cannot mount a game screen without its in-memory
                # server-confirmed session context.
                page.goto(f"{frontend_url}/game")
                expect(page).to_have_url(f"{frontend_url}/")
                expect(
                    page.get_by_role("heading", name="Choose how to play")
                ).to_be_visible()
                expect(page.locator(".board-2d")).to_have_count(0)
                expect(
                    page.get_by_text(
                        "The server readiness check could not be completed."
                    )
                ).to_be_visible()
                page.get_by_role("button", name="Retry").click()
                expect(page.get_by_text("Server is ready.")).to_be_visible()

                # Room play requires a server-issued admission result. Without
                # one, the route returns to the room-code entry surface.
                page.goto(f"{frontend_url}/multiplayer")
                expect(page).to_have_url(f"{frontend_url}/online")
                expect(
                    page.get_by_role("heading", name="Play online")
                ).to_be_visible()

                page.goto(f"{frontend_url}/unknown-screen")
                expect(
                    page.get_by_role("heading", name="Page not found")
                ).to_be_visible()

                # The running App retains its confirmed projection across
                # route changes and offers an explicit return destination.
                page.goto(f"{frontend_url}/")
                page.get_by_role("button", name="Easy").click()
                expect(page).to_have_url(f"{frontend_url}/game", timeout=15000)
                expect(page.locator(".board-2d")).to_be_visible(timeout=15000)

                page.evaluate(
                    """() => {
                      window.history.pushState({}, "", "/");
                      window.dispatchEvent(new PopStateEvent("popstate"));
                    }"""
                )
                expect(
                    page.get_by_role("button", name="Return to AI game")
                ).to_be_visible()
                page.get_by_role("button", name="Return to AI game").click()
                expect(page).to_have_url(f"{frontend_url}/game")

                # A full reload clears the runtime-owned session. The deep
                # link then falls back instead of fabricating a hydrated game.
                page.goto(f"{frontend_url}/game")
                expect(page).to_have_url(f"{frontend_url}/")
                expect(
                    page.get_by_role("heading", name="Choose how to play")
                ).to_be_visible()
                expect(page.locator(".board-2d")).to_have_count(0)
            finally:
                browser.close()
    finally:
        _stop_server_and_vite(backend, backend_thread, vite)
