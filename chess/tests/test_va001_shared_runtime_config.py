from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from backend.app.config import SharedRuntimeConfig
from backend.models import AiDifficultyTier
from backend.persistence import LocalFilesystemArtifactFileBlobStore


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    shared_directory = tmp_path / "shared"
    shared_directory.mkdir()
    return shared_directory / "config.json"


def load_config_document() -> dict[str, object]:
    return json.loads((REPOSITORY_ROOT / "shared/config.json").read_text())


def make_config_loader() -> SharedRuntimeConfig:
    return SharedRuntimeConfig(LocalFilesystemArtifactFileBlobStore())


def write_document(config_path: Path, document: object) -> None:
    config_path.write_text(json.dumps(document), encoding="utf-8")


def test_backend_and_python_frontend_projections_match_shared_source(
    config_path: Path,
) -> None:
    document = load_config_document()
    write_document(config_path, document)

    loader = make_config_loader()
    backend = loader.load_and_validate()
    frontend = loader.load_frontend_client_configuration()

    assert backend.backend_port == 8000
    assert backend.cors_allowed_origin == "http://localhost:5173"
    assert str(backend.opening_book_path).strip()
    assert str(backend.syzygy_tablebase_path).strip()
    assert {
        tier: (limits.depth, limits.time_budget_seconds)
        for tier, limits in backend.ai_tiers.items()
    } == {
        AiDifficultyTier.EASY: (4, 3.0),
        AiDifficultyTier.MEDIUM: (6, 8.0),
        AiDifficultyTier.HARD: (8, 15.0),
    }
    assert backend.min_ai_delay_ms == 1500
    assert backend.multiplayer_disconnect_timeout_seconds == 60

    assert frontend.backend_port == 8000
    assert frontend.frontend_port == 5173
    assert frontend.vite_backend_proxy_port == frontend.backend_port
    assert frontend.frontend_ws_api_base == "ws://localhost:8000"
    assert frontend.self_play_ai_tier is AiDifficultyTier.EASY
    # The self-play-only null address is intentionally not part of these projections.
    assert document["SELF_PLAY_APPLICATION_ADDRESS"] is None


@pytest.mark.parametrize(
    ("failure", "exception_type"),
    [
        ("missing", FileNotFoundError),
        ("unreadable", IsADirectoryError),
        ("malformed", json.JSONDecodeError),
        ("null_document", ValueError),
    ],
)
@pytest.mark.parametrize(
    "method_name",
    ["load_and_validate", "load_frontend_client_configuration"],
)
def test_backend_provider_fails_closed_at_filesystem_boundary(
    config_path: Path,
    failure: str,
    exception_type: type[Exception],
    method_name: str,
) -> None:
    if failure == "unreadable":
        config_path.mkdir()
    elif failure == "malformed":
        config_path.write_text("{", encoding="utf-8")
    elif failure == "null_document":
        config_path.write_text("null", encoding="utf-8")

    with pytest.raises(exception_type):
        getattr(make_config_loader(), method_name)()


def _mutate_backend_document(
    mutation: Callable[[dict[str, object]], None],
) -> dict[str, object]:
    document = copy.deepcopy(load_config_document())
    mutation(document)
    return document


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(lambda value: value.pop("BACKEND_PORT"), id="missing-port"),
        pytest.param(lambda value: value.update(BACKEND_PORT=None), id="null-port"),
        pytest.param(lambda value: value.update(BACKEND_PORT=8001), id="wrong-port"),
        pytest.param(
            lambda value: value.update(BACKEND_CORS_ALLOWED_ORIGIN=None),
            id="null-cors-origin",
        ),
        pytest.param(
            lambda value: value.update(BACKEND_CORS_ALLOWED_ORIGIN="http://localhost"),
            id="wrong-cors-origin",
        ),
        pytest.param(
            lambda value: value.update(BACKEND_OPENING_BOOK_PATH=None),
            id="null-book-path",
        ),
        pytest.param(
            lambda value: value.update(BACKEND_SYZYGY_TABLEBASE_PATH=""),
            id="empty-tablebase-path",
        ),
        pytest.param(lambda value: value.update(AI_TIERS=None), id="null-tiers"),
        pytest.param(
            lambda value: value["AI_TIERS"]["easy"].update(depth=5),
            id="wrong-tier-limit",
        ),
        pytest.param(
            lambda value: value.update(MIN_AI_DELAY_MS=None),
            id="null-minimum-delay",
        ),
        pytest.param(
            lambda value: value.update(MULTIPLAYER_DISCONNECT_TIMEOUT_SECONDS=61),
            id="wrong-disconnect-timeout",
        ),
    ],
)
def test_backend_projection_rejects_missing_null_and_fixed_value_errors(
    config_path: Path,
    mutation: Callable[[dict[str, object]], None],
) -> None:
    write_document(config_path, _mutate_backend_document(mutation))

    with pytest.raises(ValueError):
        make_config_loader().load_and_validate()


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(lambda value: value.pop("FRONTEND_PORT"), id="missing-port"),
        pytest.param(lambda value: value.update(FRONTEND_PORT=None), id="null-port"),
        pytest.param(lambda value: value.update(FRONTEND_PORT=5174), id="wrong-port"),
        pytest.param(
            lambda value: value.update(VITE_BACKEND_PROXY_PORT=8001),
            id="wrong-proxy-port",
        ),
        pytest.param(
            lambda value: value.update(FRONTEND_WS_API_BASE=None),
            id="null-websocket-base",
        ),
        pytest.param(
            lambda value: value.update(FRONTEND_WS_API_BASE="http://localhost:8000"),
            id="wrong-websocket-scheme",
        ),
        pytest.param(
            lambda value: value.update(SELF_PLAY_AI_TIER="expert"),
            id="unsupported-tier",
        ),
    ],
)
def test_python_frontend_projection_rejects_invalid_values(
    config_path: Path,
    mutation: Callable[[dict[str, object]], None],
) -> None:
    write_document(config_path, _mutate_backend_document(mutation))

    with pytest.raises(ValueError):
        make_config_loader().load_frontend_client_configuration()
