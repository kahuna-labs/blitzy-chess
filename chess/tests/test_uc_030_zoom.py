"""Browser verification for UC-030 camera zoom.

The test-only harness supplies a confirmed starting projection because this
acceptance action is limited to the board's presentation controls. It mounts
the real ThreeDimensionalBoard with its real R3F canvas and OrbitControls; no
camera or input behavior is mocked. The fixture and temporary Vite entry are
created and removed by the test, and the backend is not started or mutated.
"""

from __future__ import annotations

import socket
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


REPO_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_ROOT = REPO_ROOT / "frontend"


def _free_local_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _harness_source() -> str:
    return '''
import * as React from "react";
import { createRoot } from "react-dom/client";
import { _roots } from "@react-three/fiber";
import { ThreeDimensionalBoard } from "./components/board/ThreeDimensionalBoard";

const confirmedGame = {
  sessionId: "uc-030-test-session",
  ply: 0,
  fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  sanHistory: [],
  lastMove: null,
  sideToMove: "white",
  status: { kind: "active" },
};

function Harness() {
  const [moveIntentCount, setMoveIntentCount] = React.useState(0);

  React.useEffect(() => {
    window.__uc030CameraDistance = () => {
      const canvas = document.querySelector("canvas");
      const root = canvas && _roots.get(canvas);
      return root ? root.store.getState().camera.position.length() : null;
    };
  }, []);

  return (
    <main>
      <output
        id="confirmed-state"
        data-fen={confirmedGame.fen}
        data-ply={confirmedGame.ply}
      />
      <output id="move-intents">{moveIntentCount}</output>
      <ThreeDimensionalBoard
        confirmedGame={confirmedGame}
        orientation="white"
        onMoveIntent={() => setMoveIntentCount((count) => count + 1)}
      />
    </main>
  );
}

createRoot(document.getElementById("root")).render(<Harness />);
'''


def test_uc_030_scroll_and_pinch_zoom_only_change_camera() -> None:
    assert (FRONTEND_ROOT / "node_modules" / ".bin" / "vite").exists(), (
        "Install the pinned frontend dependencies with npm@10.8.2 before "
        "running this browser test."
    )

    token = uuid.uuid4().hex
    harness_name = f"uc030_{token}.jsx"
    html_name = f"uc030_{token}.html"
    harness_path = FRONTEND_ROOT / "src" / harness_name
    html_path = FRONTEND_ROOT / html_name
    harness_path.write_text(_harness_source(), encoding="utf-8")
    html_path.write_text(
        f'''<!doctype html>
<html><body><div id="root"></div>
<script type="module" src="/src/{harness_name}"></script>
</body></html>
''',
        encoding="utf-8",
    )

    port = _free_local_port()
    server_log = tempfile.TemporaryFile(mode="w+t")
    server = subprocess.Popen(
        [
            str(FRONTEND_ROOT / "node_modules" / ".bin" / "vite"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--strictPort",
        ],
        cwd=FRONTEND_ROOT,
        stdout=server_log,
        stderr=subprocess.STDOUT,
        text=True,
    )

    try:
        url = f"http://127.0.0.1:{port}/{html_name}"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if server.poll() is not None:
                server_log.seek(0)
                raise AssertionError(f"Vite exited before readiness:\n{server_log.read()}")
            try:
                with urlopen(url, timeout=0.5):
                    break
            except (OSError, URLError):
                time.sleep(0.1)
        else:
            raise AssertionError("Vite did not become ready within 30 seconds.")

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 960, "height": 900},
                has_touch=True,
            )
            page = context.new_page()
            page.goto(url, wait_until="networkidle")
            page.wait_for_function(
                "window.__uc030CameraDistance && "
                "window.__uc030CameraDistance() !== null",
                timeout=30_000,
            )
            canvas = page.locator("canvas")
            canvas_box = canvas.bounding_box()
            assert canvas_box is not None
            initial_distance = page.evaluate("window.__uc030CameraDistance()")

            page.mouse.move(
                canvas_box["x"] + canvas_box["width"] / 2,
                canvas_box["y"] + canvas_box["height"] / 2,
            )
            page.mouse.wheel(0, -320)
            page.wait_for_function(
                f"window.__uc030CameraDistance() < {initial_distance} - 0.25"
            )
            scroll_distance = page.evaluate("window.__uc030CameraDistance()")
            assert scroll_distance < initial_distance - 0.25
            assert page.locator("#move-intents").inner_text() == "0"

            page.get_by_role("button", name="Restore default camera").click()
            page.wait_for_function(
                f"Math.abs(window.__uc030CameraDistance() - {initial_distance}) < 0.05"
            )

            center_x = canvas_box["x"] + canvas_box["width"] / 2
            center_y = canvas_box["y"] + canvas_box["height"] / 2
            cdp = context.new_cdp_session(page)
            cdp.send(
                "Input.dispatchTouchEvent",
                {
                    "type": "touchStart",
                    "touchPoints": [
                        {"x": center_x - 80, "y": center_y, "id": 0},
                        {"x": center_x + 80, "y": center_y, "id": 1},
                    ],
                },
            )
            cdp.send(
                "Input.dispatchTouchEvent",
                {
                    "type": "touchMove",
                    "touchPoints": [
                        {"x": center_x - 120, "y": center_y, "id": 0},
                        {"x": center_x + 120, "y": center_y, "id": 1},
                    ],
                },
            )
            cdp.send(
                "Input.dispatchTouchEvent",
                {"type": "touchEnd", "touchPoints": []},
            )
            page.wait_for_function(
                f"Math.abs(window.__uc030CameraDistance() - {initial_distance}) > 0.25"
            )
            pinch_distance = page.evaluate("window.__uc030CameraDistance()")

            assert pinch_distance != initial_distance
            assert page.locator("#move-intents").inner_text() == "0"
            assert page.locator("#confirmed-state").get_attribute("data-fen") == (
                "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
            )
            assert page.locator("#confirmed-state").get_attribute("data-ply") == "0"
            assert page.evaluate("window.scrollY") == 0
            context.close()
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        server_log.close()
        harness_path.unlink(missing_ok=True)
        html_path.unlink(missing_ok=True)
