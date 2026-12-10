"""Focused UC-017 coverage for room creation through the multiplayer boundary.

The room, participant, session, six-character code, and `room.created` response
are required application behavior. The in-memory Starlette WebSocket only
captures ASGI frames for this test; it replaces no room or endpoint logic and
leaves no sockets or room state outside the test process.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal
from uuid import UUID

from fastapi import WebSocket
from starlette.types import Message

from backend.app.api.websocket_game import WebSocketEndpointGame
from backend.app.api.websocket_multiplayer import WebSocketEndpointMultiplayer
from backend.app.bootstrap import _AsyncRoomMutationCoordinator
from backend.app.config import SharedRuntimeConfig
from backend.app.game_session import AuthoritativeGameSessionController
from backend.app.multiplayer.membership_authority import (
    RoomMembershipOperationAuthorityProducer,
)
from backend.app.multiplayer.room_code_admission import RoomCodeAdmissionProducer
from backend.app.multiplayer.room_manager import MultiplayerRoomManager
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.failures import RuntimeFailure
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.models import SixCharacterRoomCode
from backend.persistence import LocalFilesystemArtifactFileBlobStore


class _UnusedFailureHandling:
    """The create-room path does not invoke game-search failure handling."""

    def propagate(self, failure: RuntimeFailure) -> None:
        raise AssertionError("Room creation must not report a game failure.")

    def logStructured(self, failure: RuntimeFailure, context: object) -> None:
        raise AssertionError("Room creation must not log a game failure.")

    def recover(self, failure: RuntimeFailure) -> Literal["fail_operation"]:
        raise AssertionError("Room creation must not recover a game failure.")


def _create_production_room_flow() -> tuple[
    MultiplayerRoomManager,
    WebSocketEndpointMultiplayer,
    AuthoritativeGameSessionController,
]:
    store = LocalFilesystemArtifactFileBlobStore()
    runtime_config = SharedRuntimeConfig(store)
    configuration: BackendChessRuntimeConfiguration = (
        runtime_config.load_and_validate()
    )
    runtime_dependencies = AISearchRuntimeDependenciesDataAccessManager(
        runtime_config,
        store,
    )
    game_endpoint = WebSocketEndpointGame()
    game_sessions = AuthoritativeGameSessionController(
        runtime_config,
        game_endpoint,
        _UnusedFailureHandling(),  # Test setup only; no AI operation is requested.
        runtime_dependencies,
    )
    rooms = MultiplayerRoomManager(
        RoomCodeAdmissionProducer(),
        RoomMembershipOperationAuthorityProducer(),
        game_sessions,
        configuration,
        _AsyncRoomMutationCoordinator(),
    )
    endpoint = WebSocketEndpointMultiplayer(rooms)
    return rooms, endpoint, game_sessions


def _make_connected_websocket() -> tuple[WebSocket, list[dict[str, Any]]]:
    sent_frames: list[dict[str, Any]] = []

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    async def send(message: Message) -> None:
        sent_frames.append(dict(message))

    scope: dict[str, Any] = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "scheme": "ws",
        "path": "/ws/multiplayer",
        "raw_path": b"/ws/multiplayer",
        "query_string": b"",
        "headers": [],
        "client": ("test-client", 1),
        "server": ("test-server", 80),
        "subprotocols": [],
    }
    websocket = WebSocket(scope, receive, send)
    asyncio.run(websocket.accept())
    return websocket, sent_frames


def test_create_room_returns_unique_six_character_code_through_websocket(
    monkeypatch: Any,
) -> None:
    rooms, endpoint, game_sessions = _create_production_room_flow()
    websocket, sent_frames = _make_connected_websocket()

    async def create_room() -> dict[str, Any]:
        await endpoint.handle_message(
            websocket,
            {"v": 1, "type": "room.create"},
            websocket,
        )
        frame = sent_frames[-1]
        assert frame["type"] == "websocket.send"
        return json.loads(frame["text"])

    first_result = asyncio.run(create_room())

    assert first_result["v"] == 1
    assert first_result["type"] == "room.created"
    first_code = SixCharacterRoomCode(first_result["room_code"])
    assert len(first_code.value) == 6
    assert all(character in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" for character in first_code.value)

    first_room_id = UUID(first_result["room_id"])
    first_room = rooms._rooms[first_room_id]
    assert first_room.room_code == first_code
    assert first_code in rooms._room_code_to_room
    assert len(first_room.participants) == 1
    assert game_sessions.get_session(first_room.game_session_id) is not None

    # Collision retry is test input only: the second create first generates
    # the occupied code, then a new code; normal creation uses secrets.choice.
    generated_characters = iter(first_code.value + "BCDEFG")
    monkeypatch.setattr(
        "backend.app.multiplayer.room_manager.secrets.choice",
        lambda alphabet: next(generated_characters),
    )
    second_result = asyncio.run(create_room())

    assert second_result["type"] == "room.created"
    second_code = SixCharacterRoomCode(second_result["room_code"])
    assert second_code.value == "BCDEFG"
    assert second_code != first_code
    assert len(rooms._rooms) == 2
    assert rooms._room_code_to_room[second_code] == UUID(second_result["room_id"])
