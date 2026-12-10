from dataclasses import dataclass

from .domain_models import AiDifficultyTier


@dataclass(frozen=True, slots=True)
class SelfPlayOrchestrationRuntimeConfiguration:
    application_address: str
    ai_tier: AiDifficultyTier
    move_delay_ms: int
