from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar
from uuid import UUID

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CollectorRegistry

from backend.app.config import SharedRuntimeConfig
from backend.app.api.health import HealthRouteHandler
from backend.app.http.response_status import FastAPIResponseStatusAdapter
from backend.app.api.initial_load import InitialLoadRouteHandler
from backend.app.api.metrics import ObservabilityMetricsRouteHandler
from backend.app.api.otlp_trace_ingest import LocalOtlpTraceIngestRoute
from backend.app.api.readiness import ReadinessProbeInterface
from backend.app.api.websocket_game import WebSocketEndpointGame
from backend.app.api.websocket_multiplayer import WebSocketEndpointMultiplayer
from backend.app.api.websocket_observability import ObservabilityWebSocketEndpoint
from backend.app.game_session import AuthoritativeGameSessionController
from backend.app.lifecycle import ApplicationLifecycleController
from backend.app.middleware.correlation_id import CorrelationIdMiddleware
from backend.app.multiplayer.membership_authority import (
    RoomMembershipOperationAuthorityProducer,
)
from backend.app.multiplayer.room_code_admission import RoomCodeAdmissionProducer
from backend.app.multiplayer.room_manager import MultiplayerRoomManager
from backend.app.observability.dashboard_artifact import (
    ObservabilityDashboardArtifactDataAccessManager,
)
from backend.app.observability.instrumentation import (
    ObservabilityInstrumentationController,
)
from backend.app.observability.trace_buffer import ObservabilityTraceBuffer
from backend.app.static_router import BuiltFrontendStaticRouter
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.concurrency import RoomMutationCoordinator
from backend.contracts.failures import FailureHandlingContract
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.persistence import LocalFilesystemArtifactFileBlobStore

if TYPE_CHECKING:
    from backend.app.main import BackendApplicationProcess


__all__ = [
    "BackendRuntimeRegistrationHost",
    "HealthRouteHandlerFactory",
    "create_built_serving_process",
    "create_development_process",
    "create_registered_application",
]


_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
_T = TypeVar("_T")

HealthRouteHandlerFactory = Callable[[FastAPI], HealthRouteHandler]


class _AsyncRoomMutationCoordinator(RoomMutationCoordinator):
    """Serializes room operations with one asynchronous lock per room."""

    def __init__(self) -> None:
        self._locks: dict[UUID, asyncio.Lock] = {}

    async def run_serialized(
        self,
        room_id: UUID,
        operation: Callable[[], Awaitable[_T]],
    ) -> _T:
        lock = self._locks.setdefault(room_id, asyncio.Lock())
        async with lock:
            return await operation()


class BackendRuntimeRegistrationHost:
    """Validates and freezes the FastAPI participant registration."""

    def __init__(self) -> None:
        self._app: FastAPI | None = None
        self._registration_frozen = False

    @property
    def app(self) -> FastAPI:
        """Return the application only after registration has completed."""
        if self._app is None:
            raise RuntimeError(
                "Backend participants have not been registered."
            )
        return self._app

    def resolveGameEndpointControllerCycle(
        self,
        websocket_endpoint_game: WebSocketEndpointGame,
        authoritative_game_session_controller: AuthoritativeGameSessionController,
    ) -> None:
        """Bind the game endpoint and controller after both have been constructed."""
        if self._registration_frozen:
            raise RuntimeError("Backend participant registration is frozen.")
        if not isinstance(websocket_endpoint_game, WebSocketEndpointGame):
            raise TypeError("The game endpoint has an invalid type.")
        if not isinstance(
            authoritative_game_session_controller,
            AuthoritativeGameSessionController,
        ):
            raise TypeError("The game-session controller has an invalid type.")

        existing_controller = websocket_endpoint_game._session_controller
        if (
            existing_controller is not None
            and existing_controller is not authoritative_game_session_controller
        ):
            raise RuntimeError(
                "The game endpoint is already bound to another controller."
            )

        existing_endpoint = (
            authoritative_game_session_controller._game_endpoint
        )
        if (
            existing_endpoint is not None
            and existing_endpoint is not websocket_endpoint_game
        ):
            raise RuntimeError(
                "The game-session controller is already bound to another endpoint."
            )

        websocket_endpoint_game._session_controller = (
            authoritative_game_session_controller
        )
        authoritative_game_session_controller._game_endpoint = (
            websocket_endpoint_game
        )

    @staticmethod
    def _validate_required_participants(
        health_route_handler: HealthRouteHandler,
        readiness_probe_interface: ReadinessProbeInterface,
        initial_load_route_handler: InitialLoadRouteHandler,
        metrics_route_handler: ObservabilityMetricsRouteHandler,
        otlp_trace_ingest_route: LocalOtlpTraceIngestRoute,
        game_endpoint: WebSocketEndpointGame,
        game_session_controller: AuthoritativeGameSessionController,
        multiplayer_endpoint: WebSocketEndpointMultiplayer,
        observability_endpoint: ObservabilityWebSocketEndpoint,
        room_manager: MultiplayerRoomManager,
        static_router: BuiltFrontendStaticRouter,
        lifecycle_controller: ApplicationLifecycleController,
        correlation_middleware: type[CorrelationIdMiddleware],
        instrumentation_controller: ObservabilityInstrumentationController,
        config: BackendChessRuntimeConfiguration,
    ) -> None:
        required_participants: tuple[tuple[str, object, type[object]], ...] = (
            ("health_route_handler", health_route_handler, HealthRouteHandler),
            (
                "readiness_probe_interface",
                readiness_probe_interface,
                ReadinessProbeInterface,
            ),
            (
                "initial_load_route_handler",
                initial_load_route_handler,
                InitialLoadRouteHandler,
            ),
            (
                "metrics_route_handler",
                metrics_route_handler,
                ObservabilityMetricsRouteHandler,
            ),
            (
                "otlp_trace_ingest_route",
                otlp_trace_ingest_route,
                LocalOtlpTraceIngestRoute,
            ),
            ("game_endpoint", game_endpoint, WebSocketEndpointGame),
            (
                "game_session_controller",
                game_session_controller,
                AuthoritativeGameSessionController,
            ),
            (
                "multiplayer_endpoint",
                multiplayer_endpoint,
                WebSocketEndpointMultiplayer,
            ),
            ("room_manager", room_manager, MultiplayerRoomManager),
            (
                "observability_endpoint",
                observability_endpoint,
                ObservabilityWebSocketEndpoint,
            ),
            ("static_router", static_router, BuiltFrontendStaticRouter),
            (
                "lifecycle_controller",
                lifecycle_controller,
                ApplicationLifecycleController,
            ),
            (
                "instrumentation_controller",
                instrumentation_controller,
                ObservabilityInstrumentationController,
            ),
            (
                "config",
                config,
                BackendChessRuntimeConfiguration,
            ),
        )

        for name, participant, expected_type in required_participants:
            if not isinstance(participant, expected_type):
                raise TypeError(
                    f"Required participant {name!r} has an invalid type."
                )

        if not isinstance(correlation_middleware, type) or not issubclass(
            correlation_middleware,
            CorrelationIdMiddleware,
        ):
            raise TypeError(
                "Required participant 'correlation_middleware' has an invalid type."
            )

        participant_instances = tuple(
            participant
            for _, participant, _ in required_participants[:-1]
        )
        if len({id(participant) for participant in participant_instances}) != len(
            participant_instances
        ):
            raise ValueError("Required backend participants must be unique.")

    def register_backend_participants(
        self,
        health_route_handler_factory: HealthRouteHandlerFactory,
        readiness_probe_interface: ReadinessProbeInterface,
        initial_load_route_handler: InitialLoadRouteHandler,
        metrics_route_handler: ObservabilityMetricsRouteHandler,
        otlp_trace_ingest_route: LocalOtlpTraceIngestRoute,
        game_endpoint: WebSocketEndpointGame,
        game_session_controller: AuthoritativeGameSessionController,
        observability_endpoint: ObservabilityWebSocketEndpoint,
        static_router: BuiltFrontendStaticRouter,
        lifecycle_controller: ApplicationLifecycleController,
        correlation_middleware: type[CorrelationIdMiddleware],
        instrumentation_controller: ObservabilityInstrumentationController,
        config: BackendChessRuntimeConfiguration,
        built_serving: bool = False,
    ) -> None:
        if self._registration_frozen:
            raise RuntimeError("Backend participant registration is frozen.")

        if not callable(health_route_handler_factory):
            raise TypeError("The health route handler factory must be callable.")
        if not isinstance(lifecycle_controller, ApplicationLifecycleController):
            raise TypeError(
                "Required participant 'lifecycle_controller' has an invalid type."
            )
        if type(built_serving) is not bool:
            raise TypeError("built_serving must be a boolean.")

        room_manager = MultiplayerRoomManager(
            RoomCodeAdmissionProducer(),
            RoomMembershipOperationAuthorityProducer(),
            game_session_controller,
            config,
            _AsyncRoomMutationCoordinator(),
        )
        multiplayer_endpoint = WebSocketEndpointMultiplayer(room_manager)
        room_manager.bind_websocket_endpoint(multiplayer_endpoint)

        candidate_app = FastAPI(lifespan=lifecycle_controller.lifespan)
        health_route_handler = health_route_handler_factory(candidate_app)

        self._validate_required_participants(
            health_route_handler,
            readiness_probe_interface,
            initial_load_route_handler,
            metrics_route_handler,
            otlp_trace_ingest_route,
            game_endpoint,
            game_session_controller,
            multiplayer_endpoint,
            observability_endpoint,
            room_manager,
            static_router,
            lifecycle_controller,
            correlation_middleware,
            instrumentation_controller,
            config,
        )

        self.resolveGameEndpointControllerCycle(
            game_endpoint,
            game_session_controller,
        )

        #  CORS uses the validated backend configuration.
        candidate_app.add_middleware(
            CORSMiddleware,
            allow_origins=[config.cors_allowed_origin],
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-Request-ID"],
            expose_headers=["X-Request-ID"],
        )
        candidate_app.add_middleware(correlation_middleware)

        #  Bind the lifecycle-owned startup sequence.
        #  Bind the existing process health response handler.
        candidate_app.add_api_route(
            "/health",
            health_route_handler.handle_health,
            methods=["GET"],
        )

        #  Bind the read-only lifecycle readiness probe.
        candidate_app.add_api_route(
            "/api/ready",
            readiness_probe_interface.get_readiness,
            methods=["GET"],
        )

        #  The initial-load response does not start a game.
        candidate_app.add_api_route(
            "/api/initial-load",
            initial_load_route_handler.getInitialLoad,
            methods=["GET"],
        )

        #  Metrics formatting remains with the instrumentation controller.
        candidate_app.add_api_route(
            "/metrics",
            metrics_route_handler.handle_metrics,
            methods=["GET"],
        )

        #  The instrumentation controller excludes this receiver from tracing.
        candidate_app.add_api_route(
            "/internal/otel/v1/traces",
            otlp_trace_ingest_route.ingest,
            methods=["POST"],
        )

        #  Register the game endpoint with its declared start and play messages.
        candidate_app.add_api_websocket_route(
            "/ws/game",
            game_endpoint.handleConnection,
        )

        #  Keep multiplayer on its separate versioned WebSocket boundary.
        candidate_app.add_api_websocket_route(
            "/ws/multiplayer",
            multiplayer_endpoint.handleConnection,
        )

        #  Register correlated dashboard-template WebSocket delivery.
        candidate_app.add_api_websocket_route(
            "/ws/observability",
            observability_endpoint.handleConnection,
        )

        #  Configure instrumentation after the backend routes are registered.
        instrumentation_controller.configure_instrumentation(
            candidate_app,
            config,
            CollectorRegistry(),
        )

        #  Register built delivery last so its SPA fallback cannot shadow backend routes.
        if built_serving:
            static_router.configureBuiltServingRoutes(
                candidate_app,
                _FRONTEND_DIST,
            )

        self._app = candidate_app
        self._registration_frozen = True


def _create_configured_backend_runtime(
    dashboard_template_path: Path,
    failure_handling: FailureHandlingContract,
    *,
    built_serving: bool,
) -> tuple[FastAPI, BackendApplicationProcess]:
    """Compose runtime participants from the shared config and local store."""
    from backend.app.main import BackendApplicationProcess

    artifact_file_store = LocalFilesystemArtifactFileBlobStore()
    shared_runtime_config = SharedRuntimeConfig(artifact_file_store)
    config = shared_runtime_config.load_and_validate()

    runtime_dependencies = AISearchRuntimeDependenciesDataAccessManager(
        shared_runtime_config,
        artifact_file_store,
    )
    lifecycle_controller = ApplicationLifecycleController(
        shared_runtime_config,
        runtime_dependencies,
    )

    game_endpoint = WebSocketEndpointGame()
    game_session_controller = AuthoritativeGameSessionController(
        shared_runtime_config,
        game_endpoint,
        failure_handling,
        runtime_dependencies,
    )

    trace_buffer = ObservabilityTraceBuffer()
    dashboard_artifact_manager = ObservabilityDashboardArtifactDataAccessManager(
        artifact_file_store,
        dashboard_template_path,
    )
    instrumentation_controller = ObservabilityInstrumentationController(
        dashboard_artifact_manager,
    )
    metrics_route_handler = ObservabilityMetricsRouteHandler(
        instrumentation_controller,
    )

    registration_host = BackendRuntimeRegistrationHost()
    process = BackendApplicationProcess(
        registration_host,
        shared_runtime_config,
    )

    def health_route_handler_factory(
        application: FastAPI,
    ) -> HealthRouteHandler:
        # The callback receives the exact app before its health route is bound.
        # The handler's process reads the completed app through this host.
        _ = application
        return HealthRouteHandler(process)

    registration_host.register_backend_participants(
        health_route_handler_factory=health_route_handler_factory,
        readiness_probe_interface=ReadinessProbeInterface(
            lifecycle_controller,
            FastAPIResponseStatusAdapter(),
        ),
        initial_load_route_handler=InitialLoadRouteHandler(),
        metrics_route_handler=metrics_route_handler,
        otlp_trace_ingest_route=LocalOtlpTraceIngestRoute(trace_buffer),
        game_endpoint=game_endpoint,
        game_session_controller=game_session_controller,
        observability_endpoint=ObservabilityWebSocketEndpoint(
            instrumentation_controller,
        ),
        static_router=BuiltFrontendStaticRouter(),
        lifecycle_controller=lifecycle_controller,
        correlation_middleware=CorrelationIdMiddleware,
        instrumentation_controller=instrumentation_controller,
        config=config,
        built_serving=built_serving,
    )
    return registration_host.app, process


def create_registered_application(
    dashboard_template_path: Path,
    failure_handling: FailureHandlingContract,
) -> FastAPI:
    """Build the configured application without built frontend routes."""
    application, _ = _create_configured_backend_runtime(
        dashboard_template_path,
        failure_handling,
        built_serving=False,
    )
    return application


def create_development_process(
    dashboard_template_path: Path,
    failure_handling: FailureHandlingContract,
) -> BackendApplicationProcess:
    """Build the registered backend process without built frontend routes."""
    _, process = _create_configured_backend_runtime(
        dashboard_template_path,
        failure_handling,
        built_serving=False,
    )
    return process


def create_built_serving_process(
    dashboard_template_path: Path,
    failure_handling: FailureHandlingContract,
) -> BackendApplicationProcess:
    """Build the configured process with built frontend routes enabled."""
    _, process = _create_configured_backend_runtime(
        dashboard_template_path,
        failure_handling,
        built_serving=True,
    )
    return process
