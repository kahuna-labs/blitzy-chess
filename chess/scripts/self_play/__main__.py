from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Literal

from scripts.self_play.artifacts_data_access import SelfPlayArtifactsDataAccessManager
from scripts.self_play.failure_contracts import RuntimeFailure
from scripts.self_play.http_correlation_context import HttpCorrelationContextFactory
from scripts.self_play.http_response_outcome import HttpResponseOutcomeInterpreter
from scripts.self_play.local_file_system import LocalFileSystem
from scripts.self_play.orchestration_controller import SelfPlayOrchestrationController
from scripts.self_play.shared_runtime_config import SharedRuntimeConfig_B


class _SubprocessBackendLifecycle:
    def __init__(self, dashboard_template_path: Path) -> None:
        self._dashboard_template_path = dashboard_template_path
        self._process: asyncio.subprocess.Process | None = None
        self._stdout_task: asyncio.Task[None] | None = None
        self._started: asyncio.Future[None] | None = None

    async def startBackendApplication(self) -> None:
        if self._process is not None and self._process.returncode is None:
            raise RuntimeError("The self-play backend process is already running.")
        self._process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "backend.app",
            "--dashboard-template-path",
            str(self._dashboard_template_path),
            stdout=asyncio.subprocess.PIPE,
        )
        self._started = asyncio.get_running_loop().create_future()
        self._stdout_task = asyncio.create_task(self._wait_for_started_signal())
        try:
            await asyncio.wait_for(asyncio.shield(self._started), timeout=60)
        except Exception:
            if self._started is not None and not self._started.done():
                self._started.cancel()
            await self.stopBackendApplication()
            raise

    async def _wait_for_started_signal(self) -> None:
        started = self._started
        process = self._process
        if process is None or process.stdout is None:
            if started is not None and not started.done():
                started.set_exception(
                    RuntimeError("The backend process startup channel is unavailable.")
                )
            return
        if started is None:
            return
        try:
            signal = await process.stdout.readline()
            if signal != b"SELF_PLAY_BACKEND_STARTED\n":
                await process.wait()
                raise RuntimeError(
                    "The backend application exited before it began serving "
                    f"(status {process.returncode})."
                )
        except Exception as error:
            if not started.done():
                started.set_exception(error)
            return
        started.set_result(None)
        await process.stdout.read()

    async def stopBackendApplication(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        if process.returncode is None:
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=15)
        except TimeoutError:
            process.kill()
            await process.wait()
        output_task = self._stdout_task
        self._stdout_task = None
        if output_task is not None and not output_task.done():
            output_task.cancel()
        if output_task is not None:
            await asyncio.gather(output_task, return_exceptions=True)
        self._started = None


class _SelfPlayFailureHandling:
    def propagate(self, failure: RuntimeFailure) -> None:
        raise RuntimeError(
            f"{failure['operation']}: {failure['message']}"
        )

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: dict[str, str],
    ) -> None:
        print(
            json.dumps({**failure, **context}, separators=(",", ":")),
            file=sys.stderr,
        )

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]:
        _ = failure
        return "fail_operation"


async def _run(arguments: argparse.Namespace) -> None:
    local_file_system = LocalFileSystem()
    controller = SelfPlayOrchestrationController(
        SharedRuntimeConfig_B(local_file_system),
        _SubprocessBackendLifecycle(Path(arguments.dashboard_template_path)),
        HttpCorrelationContextFactory(),
        HttpResponseOutcomeInterpreter(),
        SelfPlayArtifactsDataAccessManager(local_file_system),
        _SelfPlayFailureHandling(),
    )
    await controller.run(Path(arguments.transcript_destination))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run and record AI self-play.")
    parser.add_argument("--transcript-destination", required=True)
    parser.add_argument("--dashboard-template-path", required=True)
    asyncio.run(_run(parser.parse_args()))


if __name__ == "__main__":
    main()
