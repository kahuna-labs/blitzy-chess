from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from backend.app.api.health import HealthRouteHandler
from backend.app.api.readiness import ReadinessProbeInterface
from backend.app.bootstrap import (
    BackendRuntimeRegistrationHost,
    create_development_process,
)
from backend.app.runtime_failure_handler import RuntimeFailureHandler


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _register_with_arguments(
    registration_host: BackendRuntimeRegistrationHost,
    arguments: dict[str, object],
) -> None:
    register = cast(Callable[..., None], registration_host.register_backend_participants)
    register(**arguments)


def test_backend_registration_rejects_incomplete_invalid_duplicate_and_late_sets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    original_register = cast(
        Callable[..., None],
        BackendRuntimeRegistrationHost.register_backend_participants,
    )

    def capture_registration(
        registration_host: BackendRuntimeRegistrationHost,
        *args: object,
        **kwargs: object,
    ) -> None:
        if not captured:
            captured["completed_host"] = registration_host
            captured["arguments"] = dict(kwargs)
        original_register(registration_host, *args, **kwargs)

    monkeypatch.setattr(
        BackendRuntimeRegistrationHost,
        "register_backend_participants",
        capture_registration,
    )
    process = create_development_process(
        REPOSITORY_ROOT / "backend/app/observability/dashboard-template.md",
        RuntimeFailureHandler(),
    )

    completed_host = captured["completed_host"]
    assert isinstance(completed_host, BackendRuntimeRegistrationHost)
    assert completed_host is process._runtime_registration_host
    valid_arguments = captured["arguments"]
    assert isinstance(valid_arguments, dict)
    assert completed_host._registration_frozen
    completed_application = completed_host.app

    def assert_not_registered(registration_host: BackendRuntimeRegistrationHost) -> None:
        assert not registration_host._registration_frozen
        with pytest.raises(RuntimeError, match="not been registered"):
            _ = registration_host.app

    try:
        missing_configuration = dict(valid_arguments)
        missing_configuration.pop("config")
        missing_host = BackendRuntimeRegistrationHost()
        with pytest.raises(TypeError, match="config"):
            _register_with_arguments(missing_host, missing_configuration)
        assert_not_registered(missing_host)

        none_participant = dict(valid_arguments)
        none_participant["lifecycle_controller"] = None
        none_host = BackendRuntimeRegistrationHost()
        with pytest.raises(TypeError, match="lifecycle_controller"):
            _register_with_arguments(none_host, none_participant)
        assert_not_registered(none_host)

        invalid_participant = dict(valid_arguments)
        invalid_participant["correlation_middleware"] = object
        invalid_host = BackendRuntimeRegistrationHost()
        with pytest.raises(TypeError, match="correlation_middleware"):
            _register_with_arguments(invalid_host, invalid_participant)
        assert_not_registered(invalid_host)

        invalid_configuration = dict(valid_arguments)
        invalid_configuration["config"] = object()
        invalid_configuration_host = BackendRuntimeRegistrationHost()
        with pytest.raises(TypeError, match="config"):
            _register_with_arguments(invalid_configuration_host, invalid_configuration)
        assert_not_registered(invalid_configuration_host)

        class DuplicateHealthAndReadiness(
            HealthRouteHandler,
            ReadinessProbeInterface,
        ):
            pass

        duplicate = object.__new__(DuplicateHealthAndReadiness)
        duplicate_participant = dict(valid_arguments)
        duplicate_participant["health_route_handler_factory"] = (
            lambda _app: duplicate
        )
        duplicate_participant["readiness_probe_interface"] = duplicate
        duplicate_host = BackendRuntimeRegistrationHost()
        with pytest.raises(ValueError, match="must be unique"):
            _register_with_arguments(duplicate_host, duplicate_participant)
        assert_not_registered(duplicate_host)

        with pytest.raises(RuntimeError, match="frozen"):
            _register_with_arguments(completed_host, valid_arguments)
        assert completed_host.app is completed_application
    finally:
        instrumentation_controller = valid_arguments["instrumentation_controller"]
        tracer_provider = getattr(instrumentation_controller, "_tracer_provider")
        if tracer_provider is not None:
            tracer_provider.shutdown()
        FastAPIInstrumentor.uninstrument_app(completed_application)
