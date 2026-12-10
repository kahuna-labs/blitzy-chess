from __future__ import annotations

import argparse
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import FrameType
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from backend.app.config import SharedRuntimeConfig
from backend.persistence import LocalFilesystemArtifactFileBlobStore


_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _stop_process_groups(processes: list[subprocess.Popen[bytes]]) -> None:
    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and any(
        process.poll() is None for process in processes
    ):
        time.sleep(0.05)

    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass


def _raise_keyboard_interrupt(
    signum: int,
    frame: FrameType | None,
) -> None:
    _ = signum, frame
    raise KeyboardInterrupt


def _wait_for_backend_ready(
    backend: subprocess.Popen[bytes],
    backend_port: int,
) -> None:
    readiness_url = f"http://127.0.0.1:{backend_port}/api/ready"
    while backend.poll() is None:
        try:
            with urlopen(readiness_url, timeout=1) as response:
                body = json.loads(response.read())
                if response.status == 200 and body == {"status": "ready"}:
                    return
                raise RuntimeError(
                    "The backend returned an invalid readiness response."
                )
        except HTTPError as failure:
            if failure.code == 503:
                body = json.loads(failure.read())
                if body == {"status": "pending"}:
                    time.sleep(0.1)
                    continue
                if body == {"status": "failed"}:
                    raise RuntimeError(
                        "Backend resource initialization failed."
                    ) from failure
            raise RuntimeError(
                f"Backend readiness returned HTTP {failure.code}."
            ) from failure
        except URLError:
            # Uvicorn binds only after FastAPI's lifespan initialization ends.
            time.sleep(0.1)

    raise RuntimeError("The backend exited before reporting readiness.")


def run_development(npm_command: str) -> int:
    os.chdir(_REPOSITORY_ROOT)

    # Validate the same shared projections consumed by the backend and Vite.
    config = SharedRuntimeConfig(LocalFilesystemArtifactFileBlobStore())
    backend_configuration = config.load_and_validate()
    config.load_frontend_client_configuration()

    npm_prefix = shlex.split(npm_command)
    if not npm_prefix:
        raise ValueError("The configured npm command must not be empty.")

    processes: list[subprocess.Popen[bytes]] = []
    try:
        backend = subprocess.Popen(
            [sys.executable, "-m", "backend.app.main"],
            cwd=_REPOSITORY_ROOT,
            start_new_session=True,
        )
        processes.append(backend)
        _wait_for_backend_ready(backend, backend_configuration.backend_port)

        vite = subprocess.Popen(
            [
                *npm_prefix,
                "--prefix",
                str(_REPOSITORY_ROOT / "frontend"),
                "run",
                "dev",
                "--",
                "--host",
                "127.0.0.1",
            ],
            cwd=_REPOSITORY_ROOT,
            start_new_session=True,
        )
        processes.append(vite)

        while True:
            for process in processes:
                result = process.poll()
                if result is not None:
                    return result
            time.sleep(0.1)
    finally:
        _stop_process_groups(processes)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run and coordinate the backend and Vite development servers."
    )
    parser.add_argument("--npm-command", required=True)
    options = parser.parse_args()

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, _raise_keyboard_interrupt)

    try:
        return run_development(options.npm_command)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
