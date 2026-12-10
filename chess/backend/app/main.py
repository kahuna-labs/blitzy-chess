from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from backend.app.bootstrap import (
    BackendRuntimeRegistrationHost,
    create_built_serving_process,
    create_development_process,
)
from backend.app.config import SharedRuntimeConfig
from backend.app.runtime_failure_handler import RuntimeFailureHandler


_DASHBOARD_TEMPLATE_PATH = Path(
    "backend/resources/observability-dashboard-template.json"
)


__all__ = ["BackendApplicationProcess"]


class BackendApplicationProcess:
    """Hosts an already-registered FastAPI application under Uvicorn."""

    def __init__(
        self,
        runtime_registration_host: BackendRuntimeRegistrationHost | None,
        shared_runtime_config: SharedRuntimeConfig,
    ) -> None:
        self._runtime_registration_host = runtime_registration_host
        self._shared_runtime_config = shared_runtime_config

    def bind_runtime_registration_host(
        self,
        runtime_registration_host: BackendRuntimeRegistrationHost,
    ) -> None:
        """Bind the completed host after bootstrap has registered participants."""
        if not isinstance(runtime_registration_host, BackendRuntimeRegistrationHost):
            raise TypeError("The backend runtime registration host has an invalid type.")

        existing_host = self._runtime_registration_host
        if existing_host is not None and existing_host is not runtime_registration_host:
            raise RuntimeError(
                "A different backend runtime registration host is already bound."
            )

        self._runtime_registration_host = runtime_registration_host

    def run(self) -> None:
        self.create_server().run()

    def create_server(self) -> uvicorn.Server:
        """Create the configured Uvicorn server for a serving process."""
        configuration = self._shared_runtime_config.load_and_validate()
        port = configuration.backend_port

        # Accessing the host's application requires registration to be complete.
        # Uvicorn runs the registered FastAPI lifespan; registration and resource
        # initialization remain owned by their respective components.
        registration_host = self._runtime_registration_host
        if registration_host is None:
            raise RuntimeError(
                "The registered backend runtime host has not been bound."
            )
        application: FastAPI = registration_host.app
        return uvicorn.Server(uvicorn.Config(application, port=port))

    def start(self) -> None:
        self.run()

    def get_health_information(self) -> object:
        # The health boundary requires an object but deliberately leaves its
        # fields unspecified. An empty object reports that the process can serve
        # requests without inventing operational fields or reading game state.
        return {}


def main() -> int:
    """Compose and serve the registered development or built backend."""
    parser = argparse.ArgumentParser(description="Run the chess backend.")
    parser.add_argument(
        "--built-serving",
        action="store_true",
        help="serve the built frontend with SPA fallback routes",
    )
    options = parser.parse_args()
    failure_handling = RuntimeFailureHandler()

    if options.built_serving:
        process = create_built_serving_process(
            _DASHBOARD_TEMPLATE_PATH,
            failure_handling,
        )
    else:
        process = create_development_process(
            _DASHBOARD_TEMPLATE_PATH,
            failure_handling,
        )

    process.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
