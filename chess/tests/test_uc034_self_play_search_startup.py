import chess

from backend.app.config import SharedRuntimeConfig
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.models import AiDifficultyTier
from backend.persistence import LocalFilesystemArtifactFileBlobStore


def test_self_play_search_resources_initialize_startup() -> None:
    # This exercises the production startup loader and search against the
    # checked-in resource; no test-only book or fake engine is supplied.
    shared_config = SharedRuntimeConfig(LocalFilesystemArtifactFileBlobStore())
    configuration = shared_config.load_and_validate()
    dependencies = AISearchRuntimeDependenciesDataAccessManager(
        shared_config,
        LocalFilesystemArtifactFileBlobStore(),
    )

    dependencies.initializeResources()
    resources = dependencies.get_initialized_resources()
    board = chess.Board()
    result = dependencies.ai_search_engine.search(
        board,
        configuration.ai_tiers[AiDifficultyTier.EASY],
        resources,
    )

    candidate = chess.Move.from_uci(result.move.uci)
    assert board.is_legal(candidate)
    assert board.ply() == 0
    assert result.analysis.why
    assert len(result.analysis.alternatives) <= 3
