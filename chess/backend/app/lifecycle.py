from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.app.config import SharedRuntimeConfig
from backend.app.state_machines import BackendStartupReadinessStateMachine
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.models import BackendReadinessState


__all__ = ["ApplicationLifecycleController"]


class ApplicationLifecycleController:
    """Initializes backend resources and owns their recorded readiness state."""

    def __init__(
        self,
        shared_runtime_config: SharedRuntimeConfig,
        runtime_dependencies: AISearchRuntimeDependenciesDataAccessManager,
    ) -> None:
        self._shared_runtime_config = shared_runtime_config
        self._runtime_dependencies = runtime_dependencies
        self._startup_status = BackendReadinessState.PENDING
        self._startup_initialization_started = False

    @asynccontextmanager
    async def lifespan(self, app: FastAPI) -> AsyncIterator[None]:
        """Initialize startup resources before FastAPI begins serving."""
        # 
        # 
        await self.initializeStartupResources()
        yield

    async def initializeStartupResources(self) -> None:
        """Run the backend startup resource sequence."""
        await self.initializeResources()

    async def initializeResources(self) -> None:
        """Initialize configured chess resources and record the outcome."""
        if self._startup_initialization_started:
            raise RuntimeError("Backend startup resources may be initialized only once.")
        self._startup_initialization_started = True

        try:
            await asyncio.to_thread(self._initialize_configured_resources)
        except Exception:
            self.recordStartupOutcome(BackendReadinessState.FAILED)
            raise

        self.recordStartupOutcome(BackendReadinessState.READY)

    def _initialize_configured_resources(self) -> None:
        # 
        self._shared_runtime_config.load_and_validate()

        self._runtime_dependencies.initializeResources()  # 

    def recordStartupOutcome(self, outcome: BackendReadinessState) -> None:
        """Record a legal readiness transition."""
        self._startup_status = BackendStartupReadinessStateMachine.transition(
            self._startup_status,
            outcome,
        )

    async def startBackendApplication(self) -> None:
        """Initialize backend resources requested by an application run."""
        # 
        await self.initializeStartupResources()

    def getStartupStatus(self) -> BackendReadinessState:
        """Return the lifecycle-owned readiness state without mutation."""
        # 
        # 
        return self._startup_status


# 
