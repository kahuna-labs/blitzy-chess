from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from backend.models import AiDifficultyTier, AiSearchLimits


__all__ = [
    "AiSearchLimits",
    "BackendChessRuntimeConfiguration",
    "FrontendClientRuntimeConfiguration",
    "SelfPlayOrchestrationRuntimeConfiguration",
]


@dataclass(frozen=True, slots=True)
class BackendChessRuntimeConfiguration:
    backend_port: int
    cors_allowed_origin: str
    opening_book_path: Path
    syzygy_tablebase_path: Path
    ai_tiers: Mapping[AiDifficultyTier, AiSearchLimits]
    min_ai_delay_ms: int
    multiplayer_disconnect_timeout_seconds: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "ai_tiers", MappingProxyType(dict(self.ai_tiers)))


@dataclass(frozen=True, slots=True)
class SelfPlayOrchestrationRuntimeConfiguration:
    application_address: str
    ai_tier: AiDifficultyTier
    move_delay_ms: int


@dataclass(frozen=True, slots=True)
class FrontendClientRuntimeConfiguration:
    backend_port: int
    frontend_port: int
    vite_backend_proxy_port: int
    frontend_ws_api_base: str
    self_play_ai_tier: AiDifficultyTier
