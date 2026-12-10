"""UC-020 integration checks through the registered multiplayer WebSocket route.

The test uses an in-process ASGI WebSocket driver so it can exercise FastAPI's
real route, endpoint, room manager, admission producer, and game-session setup
without adding a test-only WebSocket dependency. The failure handler is a
failing sentinel: room creation and admission must not call AI failure policy.
Disconnect-timeout tasks are canceled during fixture cleanup because the
production 60-second timeout is not part of this acceptance check.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import FastAPI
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
from backend.models import (
    ChessColor,
    SixCharacterRoomCode,
)
from backend.persistence import LocalFilesystemArtifactFileBlobStore


class _UnexpectedFailureHandling:
    """Fail if room admission starts depending on unrelated AI error handling."""

    def propagate(self, failure: RuntimeFailure) -> None:
        raise AssertionError(f"Unexpected failure propagation: {failure!r}")

    def logStructured(
        self,
        failure: RuntimeFailure,
        context: dict[str, str],
    ) -> None:
        raise AssertionError(f"Unexpected failure logging: {failure!r}")

    def recover(self, failure: RuntimeFailure) -> str:
        raise AssertionError(f"Unexpected failure recovery: {failure!r}")


class _AsgiWebSocketClient:
    """Small ASGI transport driver for the app's actual WebSocket route."""

    def __init__(
        self,
        application: FastAPI,
        receive_timeout: float = 2.0,
    ) -> None:
        self._application = application
        self._receive_timeout = receive_timeout
        self._incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._outgoing: asyncio.Queue[Message] = asyncio.Queue()
        self._incoming.put_nowait({"type": "websocket.connect"})
        self._scope: dict[str, Any] = {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "scheme": "ws",
            "server": ("testserver", 80),
            "client": ("testclient", 12345),
            "root_path": "",
            "path": "/ws/multiplayer",
            "raw_path": b"/ws/multiplayer",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "subprotocols": [],
            "state": {},
        }
        self._task = asyncio.create_task(
            application(self._scope, self._receive, self._send)
        )

    async def _receive(self) -> dict[str, Any]:
        return await self._incoming.get()

    async def _send(self, event: Message) -> None:
        await self._outgoing.put(event)

    async def wait_until_accepted(self) -> None:
        event = await asyncio.wait_for(
            self._outgoing.get(),
            timeout=self._receive_timeout,
        )
        assert event["type"] == "websocket.accept"

    async def send_json(self, payload: dict[str, object]) -> None:
        await self._incoming.put(
            {
                "type": "websocket.receive",
                "text": json.dumps(payload),
            }
        )

    async def receive_json(self) -> dict[str, Any]:
        event = await asyncio.wait_for(
            self._outgoing.get(),
            timeout=self._receive_timeout,
        )
        assert event["type"] == "websocket.send"
        return json.loads(event["text"])

    async def disconnect(self) -> None:
        if self._task.done():
            return
        await self._incoming.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(self._task, timeout=self._receive_timeout)


def _application_and_manager() -> tuple[FastAPI, MultiplayerRoomManager]:
    artifact_store = LocalFilesystemArtifactFileBlobStore()
    shared_config = SharedRuntimeConfig(artifact_store)
    configuration: BackendChessRuntimeConfiguration = (
        shared_config.load_and_validate()
    )
    runtime_dependencies = AISearchRuntimeDependenciesDataAccessManager(
        shared_config,
        artifact_store,
    )
    game_endpoint = WebSocketEndpointGame()
    game_session_controller = AuthoritativeGameSessionController(
        shared_config,
        game_endpoint,
        _UnexpectedFailureHandling(),  # type: ignore[arg-type]
        runtime_dependencies,
    )
    manager = MultiplayerRoomManager(
        RoomCodeAdmissionProducer(),
        RoomMembershipOperationAuthorityProducer(),
        game_session_controller,
        configuration,
        _AsyncRoomMutationCoordinator(),
    )
    endpoint = WebSocketEndpointMultiplayer(manager)

    application = FastAPI()
    application.add_api_websocket_route(
        "/ws/multiplayer",
        endpoint.handleConnection,
    )
    return application, manager


async def _exercise_join_flow() -> None:
    application, manager = _application_and_manager()
    clients: list[_AsgiWebSocketClient] = []

    async def connect() -> _AsgiWebSocketClient:
        client = _AsgiWebSocketClient(application)
        clients.append(client)
        await client.wait_until_accepted()
        return client

    try:
        creator = await connect()
        await creator.send_json({"v": 1, "type": "room.create"})
        created = await creator.receive_json()
        assert created["type"] == "room.created"
        assert set(created) == {
            "v",
            "type",
            "room_id",
            "room_code",
            "participant_token",
        }
        room_code = SixCharacterRoomCode(created["room_code"])
        assert len(room_code.value) == 6

        room_id = next(
            room_id
            for room_id, room in manager._rooms.items()
            if room.room_code == room_code
        )
        room = manager._rooms[room_id]
        initial_participants = set(room.participants)

        short_code_client = await connect()
        await short_code_client.send_json(
            {"v": 1, "type": "room.join", "room_code": "SHORT"}
        )
        short_code_failure = await short_code_client.receive_json()
        assert short_code_failure == {"v": 1, "type": "room.operation_failed"}
        assert set(room.participants) == initial_participants
        assert short_code_client._outgoing.empty()

        unknown_code_client = await connect()
        await unknown_code_client.send_json(
            {"v": 1, "type": "room.join", "room_code": "!!!!!!"}
        )
        unknown_code_failure = await unknown_code_client.receive_json()
        assert unknown_code_failure == {"v": 1, "type": "room.operation_failed"}
        assert set(room.participants) == initial_participants
        assert unknown_code_client._outgoing.empty()

        joiner = await connect()
        await joiner.send_json(
            {"v": 1, "type": "room.join", "room_code": room_code.value}
        )
        joined = await joiner.receive_json()
        assert joined["type"] == "room.joined"
        assert joined["room_id"] == created["room_id"]
        assert set(joined) == {"v", "type", "room_id", "participant_token"}

        joining_token = next(
            token
            for token in room.participants
            if token.value == joined["participant_token"]
        )
        assert room.participants[joining_token].color is ChessColor.BLACK
        assert len(room.participants) == 2

        creator_snapshot = await creator.receive_json()
        joiner_snapshot = await joiner.receive_json()
        for snapshot in (creator_snapshot, joiner_snapshot):
            assert snapshot["type"] == "room.snapshot"
            assert snapshot["room_id"] == created["room_id"]
            assert snapshot["snapshot"]["ply"] == 0
            assert snapshot["snapshot"]["san_history"] == []
        assert joiner_snapshot["snapshot"]["status"] == {"kind": "active"}

        full_room_client = await connect()
        participants_before_full_room_join = set(room.participants)
        await full_room_client.send_json(
            {"v": 1, "type": "room.join", "room_code": room_code.value}
        )
        full_room_failure = await full_room_client.receive_json()
        assert full_room_failure == {"v": 1, "type": "room.operation_failed"}
        assert set(room.participants) == participants_before_full_room_join
        assert full_room_client._outgoing.empty()
    finally:
        for client in clients:
            await client.disconnect()
        disconnect_tasks = tuple(manager._disconnect_tasks.values())
        for task in disconnect_tasks:
            task.cancel()
        if disconnect_tasks:
            await asyncio.gather(*disconnect_tasks, return_exceptions=True)
        assert all(task.done() for task in disconnect_tasks)


def test_uc_020_join_existing_room_by_code_over_multiplayer_websocket() -> None:
    asyncio.run(_exercise_join_flow())
