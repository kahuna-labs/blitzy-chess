import json
from pathlib import Path

from .configuration import SelfPlayOrchestrationRuntimeConfiguration
from .domain_models import AiDifficultyTier
from .persistence_contracts import (
    LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
)


class SharedRuntimeConfig_B:
    def __init__(
        self,
        local_file_system: LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore,
    ) -> None:
        self._local_file_system = local_file_system

    def load_and_validate(self) -> SelfPlayOrchestrationRuntimeConfiguration:
        # 
        config_path = Path("shared/config.json")
        with self._local_file_system.open_text_for_read(config_path) as stream:
            raw_configuration: object = json.load(stream)

        if not isinstance(raw_configuration, dict):
            raise ValueError("shared/config.json must contain a JSON object.")

        application_address: object = raw_configuration[
            "SELF_PLAY_APPLICATION_ADDRESS"
        ]
        if not isinstance(application_address, str) or application_address == "":
            raise ValueError(
                "SELF_PLAY_APPLICATION_ADDRESS must be a non-empty string."
            )

        move_delay_ms: object = raw_configuration["SELF_PLAY_MOVE_DELAY_MS"]
        if (
            not isinstance(move_delay_ms, int)
            or isinstance(move_delay_ms, bool)
            or move_delay_ms != 5000
        ):
            raise ValueError("SELF_PLAY_MOVE_DELAY_MS must be 5000.")

        ai_tier_value: object = raw_configuration["SELF_PLAY_AI_TIER"]
        if not isinstance(ai_tier_value, str):
            raise ValueError("SELF_PLAY_AI_TIER must be a configured tier.")
        ai_tier = AiDifficultyTier(ai_tier_value)

        return SelfPlayOrchestrationRuntimeConfiguration(
            application_address=application_address,
            ai_tier=ai_tier,
            move_delay_ms=move_delay_ms,
        )
