from __future__ import annotations

import json
from math import isfinite
from pathlib import Path
from typing import Mapping, cast
from urllib.parse import urlsplit

from backend.configuration import (
    BackendChessRuntimeConfiguration,
    FrontendClientRuntimeConfiguration,
    SelfPlayOrchestrationRuntimeConfiguration,
)
from backend.models import AiDifficultyTier, AiSearchLimits
from backend.persistence import (
    LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
)


__all__ = ["SharedRuntimeConfig"]


_SHARED_CONFIGURATION_PATH = Path("shared/config.json")


def _json_object(value: object, description: str) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ValueError(f"{description} must be a JSON object.")
    if any(not isinstance(key, str) for key in value):
        raise ValueError(f"{description} must have string keys.")
    return cast(Mapping[str, object], value)


def _required_member(
    value: Mapping[str, object],
    key: str,
    description: str,
) -> object:
    if key not in value:
        raise ValueError(f"Required configuration value {description} is missing.")
    return value[key]


def _required_nonempty_string(value: object, description: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{description} must be a non-empty string.")
    return value


def _required_integer(value: object, description: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"{description} must be an integer.")
    return value


def _required_positive_integer(value: object, description: str) -> int:
    result = _required_integer(value, description)
    if result <= 0:
        raise ValueError(f"{description} must be greater than zero.")
    return result


def _required_port(value: object, description: str) -> int:
    port = _required_integer(value, description)
    if not 1 <= port <= 65535:
        raise ValueError(f"{description} must be between 1 and 65535.")
    return port


def _required_positive_finite_number(value: object, description: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{description} must be a positive finite number.")
    return float(value)


def _required_cors_origin(value: object) -> str:
    origin = _required_nonempty_string(
        value,
        "BACKEND_CORS_ALLOWED_ORIGIN",
    )
    parsed_origin = urlsplit(origin)
    # Accessing the parsed port validates its syntax and range.
    _ = parsed_origin.port

    if (
        parsed_origin.scheme not in ("http", "https")
        or parsed_origin.hostname is None
        or parsed_origin.path
        or parsed_origin.query
        or parsed_origin.fragment
        or parsed_origin.username is not None
        or parsed_origin.password is not None
    ):
        raise ValueError("BACKEND_CORS_ALLOWED_ORIGIN must be an HTTP(S) origin.")
    if origin != "http://localhost:5173":
        raise ValueError(
            "BACKEND_CORS_ALLOWED_ORIGIN must be http://localhost:5173."
        )
    return origin


def _required_websocket_api_base(value: object) -> str:
    address = _required_nonempty_string(value, "FRONTEND_WS_API_BASE")
    parsed_address = urlsplit(address)
    # Accessing the parsed port validates its syntax and range.
    _ = parsed_address.port
    if parsed_address.scheme not in ("ws", "wss") or parsed_address.hostname is None:
        raise ValueError("FRONTEND_WS_API_BASE must be an absolute WebSocket URL.")
    return address


class SharedRuntimeConfig:
    """Loads and validates runtime projections from the shared settings document."""

    def __init__(
        self,
        artifact_file_store: LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
    ) -> None:
        self._artifact_file_store = artifact_file_store

    def _load_shared_document(self) -> Mapping[str, object]:
        with self._artifact_file_store.open_text_for_read(
            _SHARED_CONFIGURATION_PATH
        ) as configuration_file:
            raw_document: object = json.load(configuration_file)
        return _json_object(raw_document, "Shared configuration")

    def load_frontend_client_configuration(
        self,
    ) -> FrontendClientRuntimeConfiguration:
        """Return the validated browser and Vite projection."""
        document = self._load_shared_document()
        backend_port = _required_port(
            _required_member(document, "BACKEND_PORT", "BACKEND_PORT"),
            "BACKEND_PORT",
        )
        if backend_port != 8000:
            raise ValueError("BACKEND_PORT must be 8000.")
        frontend_port = _required_port(
            _required_member(document, "FRONTEND_PORT", "FRONTEND_PORT"),
            "FRONTEND_PORT",
        )
        vite_backend_proxy_port = _required_port(
            _required_member(
                document,
                "VITE_BACKEND_PROXY_PORT",
                "VITE_BACKEND_PROXY_PORT",
            ),
            "VITE_BACKEND_PROXY_PORT",
        )

        if frontend_port != 5173:
            raise ValueError("FRONTEND_PORT must be 5173.")
        if vite_backend_proxy_port != 8000:
            raise ValueError("VITE_BACKEND_PROXY_PORT must be 8000.")
        if vite_backend_proxy_port != backend_port:
            raise ValueError("VITE_BACKEND_PROXY_PORT must match BACKEND_PORT.")

        frontend_ws_api_base = _required_websocket_api_base(
            _required_member(
                document,
                "FRONTEND_WS_API_BASE",
                "FRONTEND_WS_API_BASE",
            )
        )
        self_play_ai_tier = AiDifficultyTier(
            _required_nonempty_string(
                _required_member(
                    document,
                    "SELF_PLAY_AI_TIER",
                    "SELF_PLAY_AI_TIER",
                ),
                "SELF_PLAY_AI_TIER",
            )
        )

        return FrontendClientRuntimeConfiguration(
            backend_port=backend_port,
            frontend_port=frontend_port,
            vite_backend_proxy_port=vite_backend_proxy_port,
            frontend_ws_api_base=frontend_ws_api_base,
            self_play_ai_tier=self_play_ai_tier,
        )

    def load_self_play_orchestration_configuration(
        self,
    ) -> SelfPlayOrchestrationRuntimeConfiguration:
        """Return the validated self-play orchestration projection."""
        document = self._load_shared_document()
        application_address = _required_nonempty_string(
            _required_member(
                document,
                "SELF_PLAY_APPLICATION_ADDRESS",
                "SELF_PLAY_APPLICATION_ADDRESS",
            ),
            "SELF_PLAY_APPLICATION_ADDRESS",
        )
        move_delay_ms = _required_integer(
            _required_member(
                document,
                "SELF_PLAY_MOVE_DELAY_MS",
                "SELF_PLAY_MOVE_DELAY_MS",
            ),
            "SELF_PLAY_MOVE_DELAY_MS",
        )
        if move_delay_ms != 5000:
            raise ValueError("SELF_PLAY_MOVE_DELAY_MS must be 5000.")

        ai_tier = AiDifficultyTier(
            _required_nonempty_string(
                _required_member(
                    document,
                    "SELF_PLAY_AI_TIER",
                    "SELF_PLAY_AI_TIER",
                ),
                "SELF_PLAY_AI_TIER",
            )
        )
        return SelfPlayOrchestrationRuntimeConfiguration(
            application_address=application_address,
            ai_tier=ai_tier,
            move_delay_ms=move_delay_ms,
        )

    def load_and_validate(self) -> BackendChessRuntimeConfiguration:
        """Load the shared document and return its immutable backend projection."""
        document = self._load_shared_document()

        backend_port = _required_port(
            _required_member(document, "BACKEND_PORT", "BACKEND_PORT"),
            "BACKEND_PORT",
        )
        if backend_port != 8000:
            raise ValueError("BACKEND_PORT must be 8000.")

        cors_allowed_origin = _required_cors_origin(
            _required_member(
                document,
                "BACKEND_CORS_ALLOWED_ORIGIN",
                "BACKEND_CORS_ALLOWED_ORIGIN",
            )
        )

        opening_book_path = Path(
            _required_nonempty_string(
                _required_member(
                    document,
                    "BACKEND_OPENING_BOOK_PATH",
                    "BACKEND_OPENING_BOOK_PATH",
                ),
                "BACKEND_OPENING_BOOK_PATH",
            )
        )
        syzygy_tablebase_path = Path(
            _required_nonempty_string(
                _required_member(
                    document,
                    "BACKEND_SYZYGY_TABLEBASE_PATH",
                    "BACKEND_SYZYGY_TABLEBASE_PATH",
                ),
                "BACKEND_SYZYGY_TABLEBASE_PATH",
            )
        )

        raw_tiers = _json_object(
            _required_member(document, "AI_TIERS", "AI_TIERS"),
            "AI_TIERS",
        )
        expected_tiers = {tier.value for tier in AiDifficultyTier}
        if set(raw_tiers) != expected_tiers:
            raise ValueError("AI_TIERS must define exactly the supported tiers.")

        expected_limits = {
            AiDifficultyTier.EASY: (4, 3),
            AiDifficultyTier.MEDIUM: (6, 8),
            AiDifficultyTier.HARD: (8, 15),
        }
        ai_tiers: dict[AiDifficultyTier, AiSearchLimits] = {}
        for tier in AiDifficultyTier:
            tier_configuration = _json_object(
                raw_tiers[tier.value],
                f"AI_TIERS.{tier.value}",
            )
            depth = _required_positive_integer(
                _required_member(
                    tier_configuration,
                    "depth",
                    f"AI_TIERS.{tier.value}.depth",
                ),
                f"AI_TIERS.{tier.value}.depth",
            )
            time_budget_seconds = _required_positive_finite_number(
                _required_member(
                    tier_configuration,
                    "time_budget_seconds",
                    f"AI_TIERS.{tier.value}.time_budget_seconds",
                ),
                f"AI_TIERS.{tier.value}.time_budget_seconds",
            )
            expected_depth, expected_time_budget = expected_limits[tier]
            if (
                depth != expected_depth
                or time_budget_seconds != expected_time_budget
            ):
                raise ValueError(
                    f"AI_TIERS.{tier.value} must use depth {expected_depth} "
                    f"and time budget {expected_time_budget} seconds."
                )
            ai_tiers[tier] = AiSearchLimits(
                depth=depth,
                time_budget_seconds=time_budget_seconds,
            )

        min_ai_delay_ms = _required_integer(
            _required_member(
                document,
                "MIN_AI_DELAY_MS",
                "MIN_AI_DELAY_MS",
            ),
            "MIN_AI_DELAY_MS",
        )
        if min_ai_delay_ms != 1500:
            raise ValueError("MIN_AI_DELAY_MS must be 1500.")

        # The checked-in JSON key and canonical configuration model define this mapping.
        multiplayer_disconnect_timeout_seconds = _required_integer(
            _required_member(
                document,
                "MULTIPLAYER_DISCONNECT_TIMEOUT_SECONDS",
                "MULTIPLAYER_DISCONNECT_TIMEOUT_SECONDS",
            ),
            "MULTIPLAYER_DISCONNECT_TIMEOUT_SECONDS",
        )
        if multiplayer_disconnect_timeout_seconds != 60:
            raise ValueError(
                "MULTIPLAYER_DISCONNECT_TIMEOUT_SECONDS must be 60."
            )

        return BackendChessRuntimeConfiguration(
            backend_port=backend_port,
            cors_allowed_origin=cors_allowed_origin,
            opening_book_path=opening_book_path,
            syzygy_tablebase_path=syzygy_tablebase_path,
            ai_tiers=ai_tiers,
            min_ai_delay_ms=min_ai_delay_ms,
            multiplayer_disconnect_timeout_seconds=(
                multiplayer_disconnect_timeout_seconds
            ),
        )
