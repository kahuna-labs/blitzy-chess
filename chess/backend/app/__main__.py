from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path
from typing import Literal

from backend.app.bootstrap import create_built_serving_process
from backend.contracts.failures import RuntimeFailure


class _BackendFailureHandling:
    def propagate(self, failure: RuntimeFailure) -> None:
        raise RuntimeError(
            f"{failure.operation}: {failure.message}"
        )

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: dict[str, str],
    ) -> None:
        logging.getLogger("backend").error(
            json.dumps(
                {
                    "class": failure.failure_class,
                    "operation": failure.operation,
                    "message": failure.message,
                    **({"correlationId": failure.correlationId}
                       if failure.correlationId is not None else {}),
                    **context,
                },
                separators=(",", ":"),
            )
        )

    def recover(
        self,
        failure: RuntimeFailure,
    ) -> Literal["retry_by_user", "degrade", "preserve_state", "fail_operation"]:
        _ = failure
        return "fail_operation"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the built chess application.")
    parser.add_argument("--dashboard-template-path", required=True)
    arguments = parser.parse_args()
    process = create_built_serving_process(
        Path(arguments.dashboard_template_path),
        _BackendFailureHandling(),
    )

    async def serve() -> None:
        server = process.create_server()
        serving = asyncio.create_task(server.serve())
        while not server.started:
            if serving.done():
                await serving
                raise RuntimeError("Uvicorn exited before the backend started.")
            await asyncio.sleep(0.01)
        print("SELF_PLAY_BACKEND_STARTED", flush=True)
        await serving

    asyncio.run(serve())


if __name__ == "__main__":
    main()
