"""Browser verification for UC-029's actual 3D board camera interaction.

The fixture supplies one confirmed starting snapshot and records move intents. That
snapshot and callback are test setup only; the rendered board, scene, pointer
handlers, and OrbitControls are the application implementations. The UC is a
presentation interaction, so the test does not start or replace a game server.
"""

from __future__ import annotations

import socket
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import TextIO
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
INITIAL_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


HARNESS = r'''import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import * as THREE from "three";

import { ThreeDimensionalBoard } from "./components/board/ThreeDimensionalBoard";
import type { ConfirmedGameClientProjection } from "./types/clientRuntime";
import type { ChessColor, ChessMove } from "./types/domain";

declare global {
  interface Window {
    __uc029CameraPose?: { position: number[]; quaternion: number[] };
    __uc029SquarePoint?: (square: string, height: number) => { x: number; y: number };
  }
}

// Observe the real camera while preserving Three.js behavior; this test probe
// adds no alternate camera or controls implementation.
const originalLookAt = THREE.PerspectiveCamera.prototype.lookAt;
THREE.PerspectiveCamera.prototype.lookAt = function (...args) {
  const result = originalLookAt.apply(this, args);
  window.__uc029CameraPose = {
    position: this.position.toArray(),
    quaternion: this.quaternion.toArray(),
  };
  return result;
};

const confirmedGame: ConfirmedGameClientProjection = {
  sessionId: "uc029-camera-fixture",
  ply: 0,
  fen: "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
  sanHistory: [],
  lastMove: null,
  sideToMove: "white",
  status: { kind: "active" },
};

function Harness(): React.JSX.Element {
  const [orientation, setOrientation] = useState<ChessColor>("white");
  const [moveIntents, setMoveIntents] = useState<ChessMove[]>([]);

  useEffect(() => {
    window.__uc029SquarePoint = (square, height) => {
      const canvas = document.querySelector("canvas");
      if (canvas === null) throw new Error("The 3D canvas is missing.");

      const bounds = canvas.getBoundingClientRect();
      const camera = new THREE.PerspectiveCamera(38, bounds.width / bounds.height, 0.1, 1000);
      camera.position.set(6.8, 8.8, 7.2);
      camera.lookAt(0, 0, 0);
      camera.updateProjectionMatrix();
      camera.updateMatrixWorld();

      const file = square.charCodeAt(0) - 97;
      const rank = Number(square.charAt(1)) - 1;
      const displayedFile = orientation === "white" ? file : 7 - file;
      const displayedRank = orientation === "white" ? rank : 7 - rank;
      const projected = new THREE.Vector3(
        displayedFile - 3.5,
        height,
        3.5 - displayedRank,
      ).project(camera);

      return {
        x: bounds.left + ((projected.x + 1) / 2) * bounds.width,
        y: bounds.top + ((1 - projected.y) / 2) * bounds.height,
      };
    };

    return () => {
      delete window.__uc029SquarePoint;
    };
  }, [orientation]);

  function recordMoveIntent(move: ChessMove): void {
    setMoveIntents((current) => [...current, move]);
  }

  return (
    <main>
      <output id="confirmed-fen">{confirmedGame.fen}</output>
      <output id="orientation">{orientation}</output>
      <output id="move-count">{moveIntents.length}</output>
      <output id="last-move-intent">
        {moveIntents.length === 0
          ? ""
          : `${moveIntents.at(-1)?.fromSquare}${moveIntents.at(-1)?.toSquare}`}
      </output>
      <ThreeDimensionalBoard
        confirmedGame={confirmedGame}
        orientation={orientation}
        onOrientationToggle={() =>
          setOrientation((current) => (current === "white" ? "black" : "white"))
        }
        onMoveIntent={recordMoveIntent}
      />
    </main>
  );
}

const root = document.getElementById("root");
if (root === null) throw new Error("The test page root is missing.");
createRoot(root).render(<Harness />);
'''


def _available_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def _wait_for_vite(
    url: str,
    process: subprocess.Popen[str],
    output: TextIO,
) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            output.seek(0)
            raise AssertionError(f"Vite exited before becoming ready:\n{output.read()}")
        try:
            with urlopen(url, timeout=1):
                return
        except OSError:
            time.sleep(0.1)
    output.seek(0)
    raise AssertionError(f"Vite did not become ready:\n{output.read()}")


def _camera_pose_matches(actual: dict[str, list[float]], expected: dict[str, list[float]]) -> bool:
    return all(
        abs(actual[component][index] - expected[component][index]) < 1e-5
        for component in ("position", "quaternion")
        for index in range(len(expected[component]))
    )


def _camera_pose_changed(actual: dict[str, list[float]], expected: dict[str, list[float]]) -> bool:
    return any(
        abs(actual[component][index] - expected[component][index]) > 1e-3
        for component in ("position", "quaternion")
        for index in range(len(expected[component]))
    )


def test_uc029_three_dimensional_camera_control_preserves_selection_and_state() -> None:
    """A camera drag changes only the view, leaving selection usable and state intact."""
    vite = FRONTEND / "node_modules" / ".bin" / "vite"
    assert vite.exists(), "Install the frontend dependencies with npm ci first."

    token = uuid.uuid4().hex
    html_path = FRONTEND / f"uc029-camera-{token}.html"
    source_path = FRONTEND / "src" / f"uc029Camera_{token}.tsx"
    html_path.write_text(
        '<!doctype html><html><body><div id="root"></div>'
        f'<script type="module" src="/src/{source_path.name}"></script>'
        "</body></html>",
        encoding="utf-8",
    )
    source_path.write_text(HARNESS, encoding="utf-8")

    server_output = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")
    server: subprocess.Popen[str] | None = None
    try:
        port = _available_port()
        server = subprocess.Popen(
            [
                str(vite),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--strictPort",
            ],
            cwd=FRONTEND,
            stdout=server_output,
            stderr=subprocess.STDOUT,
            text=True,
        )
        page_url = f"http://127.0.0.1:{port}/{html_path.name}"
        _wait_for_vite(page_url, server, server_output)

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                args=["--use-gl=angle", "--use-angle=swiftshader"]
            )
            page = browser.new_page(viewport={"width": 960, "height": 900})
            page_errors: list[str] = []
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.goto(page_url, wait_until="domcontentloaded")
            canvas = page.locator("canvas")
            canvas.wait_for(state="visible")
            page.wait_for_function("window.__uc029SquarePoint !== undefined")
            page.wait_for_timeout(700)

            # First establish that the fixture coordinates select e2 and target e4.
            baseline_source = page.evaluate("window.__uc029SquarePoint('e2', 0.4)")
            page.mouse.click(baseline_source["x"], baseline_source["y"])
            page.wait_for_timeout(150)
            baseline_destination = page.evaluate(
                "window.__uc029SquarePoint('e4', 0.015)"
            )
            page.mouse.click(
                baseline_destination["x"], baseline_destination["y"]
            )
            page.wait_for_timeout(150)
            assert page.locator("#move-count").inner_text() == "1"
            assert page.locator("#last-move-intent").inner_text() == "e2e4"

            page.reload(wait_until="domcontentloaded")
            canvas.wait_for(state="visible")
            page.wait_for_function("window.__uc029SquarePoint !== undefined")
            page.wait_for_timeout(700)

            initial_pose = page.evaluate("window.__uc029CameraPose")
            source = page.evaluate("window.__uc029SquarePoint('e2', 0.4)")
            page.mouse.click(source["x"], source["y"])
            page.wait_for_timeout(150)
            assert page.locator("#move-count").inner_text() == "0"
            assert page.locator("#confirmed-fen").inner_text() == INITIAL_FEN

            page.mouse.move(source["x"], source["y"])
            page.mouse.down()
            page.mouse.move(source["x"] + 130, source["y"] + 75, steps=12)
            page.mouse.up()
            page.wait_for_timeout(900)
            rotated_pose = page.evaluate("window.__uc029CameraPose")

            assert _camera_pose_changed(rotated_pose, initial_pose), (
                "Dragging left the camera pose unchanged."
            )
            assert page.locator("#move-count").inner_text() == "0"
            assert page.locator("#confirmed-fen").inner_text() == INITIAL_FEN

            page.get_by_role("button", name="Restore default camera").click()
            page.wait_for_timeout(900)
            restored_pose = page.evaluate("window.__uc029CameraPose")
            assert _camera_pose_matches(restored_pose, initial_pose), (
                "Default camera did not restore the initial camera pose."
            )

            destination = page.evaluate("window.__uc029SquarePoint('e4', 0.015)")
            page.mouse.click(destination["x"], destination["y"])
            page.wait_for_timeout(150)
            assert page.locator("#move-count").inner_text() == "1"
            assert page.locator("#last-move-intent").inner_text() == "e2e4"
            assert page.locator("#confirmed-fen").inner_text() == INITIAL_FEN

            page.get_by_role("button", name="Reverse board orientation").click()
            assert page.locator("#orientation").inner_text() == "black"
            assert page.get_by_role("button", name="Reverse board orientation").get_attribute(
                "aria-pressed"
            ) == "true"
            assert page.locator("#move-count").inner_text() == "1"
            assert page.locator("#confirmed-fen").inner_text() == INITIAL_FEN
            assert not page_errors, f"Browser errors: {page_errors}"
    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        server_output.close()
        html_path.unlink(missing_ok=True)
        source_path.unlink(missing_ok=True)
