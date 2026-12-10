"""Focused WebSocket integration checks for UC-033 multiplayer authority."""

import asyncio
import json
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI
from starlette.types import Message, Scope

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
from backend.app.runtime_failure_handler import RuntimeFailureHandler
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.room_authority import RoomOperationAuthority
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.models import (
    AuthoritativeMultiplayerRoomAggregate,
    ChessColor,
    ParticipantConnectionState,
    RoomParticipantBinding,
    RoomMemberOperation,
    RoomMemberOperationDecision,
    RoomParticipantBinding,
    RoomParticipantToken,
    SixCharacterRoomCode,
)
from backend.persistence import LocalFilesystemArtifactFileBlobStore


class _RecordingRoomAuthority(RoomOperationAuthority):
    """Observe calls while delegating normal decisions to the production producer."""

    def __init__(self) -> None:
        self._producer = RoomMembershipOperationAuthorityProducer()
        self.denied: set[tuple[RoomParticipantToken, RoomMemberOperation]] = set()
        self.calls: list[
            tuple[RoomParticipantToken, RoomMemberOperation, RoomMemberOperationDecision]
        ] = []

    def evaluateRoomMemberOperationAuthority(
        self,
        participant: RoomParticipantBinding,
        room: AuthoritativeMultiplayerRoomAggregate,
        operation: RoomMemberOperation,
    ) -> RoomMemberOperationDecision:
        key = (participant.participant_token, operation)
        if key in self.denied:
            decision = RoomMemberOperationDecision.DENY
        else:
            decision = self._producer.evaluateRoomMemberOperationAuthority(
                participant,
                room,
                operation,
            )
        self.calls.append((participant.participant_token, operation, decision))
        return decision


class _InProcessWebSocketClient:
    """Drive the real FastAPI WebSocket route with ASGI events, without httpx."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app
        self._incoming: asyncio.Queue[Message] = asyncio.Queue()
        self._outgoing: asyncio.Queue[Message] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._connect_sent = False

    async def _receive(self) -> Message:
        if not self._connect_sent:
            self._connect_sent = True
            return {"type": "websocket.connect"}
        return await self._incoming.get()

    async def _send(self, event: Message) -> None:
        await self._outgoing.put(event)

    async def start(self) -> None:
        scope: Scope = {
            "type": "websocket",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "scheme": "ws",
            "path": "/ws/multiplayer",
            "raw_path": b"/ws/multiplayer",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver")],
            "client": ("testclient", 12345),
            "server": ("testserver", 80),
            "subprotocols": [],
            "state": {},
        }
        self._task = asyncio.create_task(self._app(scope, self._receive, self._send))
        accepted = await asyncio.wait_for(self._outgoing.get(), timeout=1)
        assert accepted["type"] == "websocket.accept"

    async def send_json(self, message: dict[str, Any]) -> None:
        await self._incoming.put(
            {"type": "websocket.receive", "text": json.dumps(message)}
        )

    async def receive_json(self, timeout: float = 1) -> dict[str, Any]:
        event = await asyncio.wait_for(self._outgoing.get(), timeout=timeout)
        assert event["type"] == "websocket.send"
        text = event.get("text")
        assert isinstance(text, str)
        result: Any = json.loads(text)
        assert isinstance(result, dict)
        return result

    async def assert_no_message(self, timeout: float = 0.05) -> None:
        try:
            await asyncio.wait_for(self._outgoing.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return
        raise AssertionError("A denied room-state read disclosed a message.")

    async def close(self) -> None:
        await self._incoming.put({"type": "websocket.disconnect", "code": 1000})
        if self._task is not None:
            await asyncio.wait_for(self._task, timeout=1)


@asynccontextmanager
async def _open_websocket(
    app: FastAPI,
) -> AsyncIterator[_InProcessWebSocketClient]:
    socket = _InProcessWebSocketClient(app)
    await socket.start()
    try:
        yield socket
    finally:
        await socket.close()


def _build_multiplayer_app() -> tuple[FastAPI, MultiplayerRoomManager, _RecordingRoomAuthority]:
    authority = _RecordingRoomAuthority()

    # Construct the actual runtime dependencies without opening search
    # resources; multiplayer session creation and move handling do not use AI.
    artifact_file_store = LocalFilesystemArtifactFileBlobStore()
    shared_runtime_config = SharedRuntimeConfig(artifact_file_store)
    runtime_dependencies = AISearchRuntimeDependenciesDataAccessManager(
        shared_runtime_config,
        artifact_file_store,
    )
    session_controller = AuthoritativeGameSessionController(
        shared_runtime_config=shared_runtime_config,
        game_endpoint=WebSocketEndpointGame(),
        failure_handling=RuntimeFailureHandler(),
        runtime_dependencies=runtime_dependencies,
    )
    manager = MultiplayerRoomManager(
        room_code_admission=RoomCodeAdmissionProducer(),
        room_operation_authority=authority,
        game_session_controller=session_controller,
        configuration=BackendChessRuntimeConfiguration(
            backend_port=8000,
            cors_allowed_origin="http://localhost:5173",
            opening_book_path=Path("test-only-opening-book"),
            syzygy_tablebase_path=Path("test-only-syzygy"),
            ai_tiers={},
            min_ai_delay_ms=1500,
            multiplayer_disconnect_timeout_seconds=60,
        ),
        mutation_coordinator=_AsyncRoomMutationCoordinator(),
    )
    endpoint = WebSocketEndpointMultiplayer(manager)
    app = FastAPI()
    # Keep the actual production WebSocket route and handler; unrelated app
    # instrumentation and AI startup resources are outside this UC test.
    app.add_api_websocket_route("/ws/multiplayer", endpoint.handleConnection)
    return app, manager, authority


async def _exercise_multiplayer_flow(
    app: FastAPI,
    manager: MultiplayerRoomManager,
    authority: _RecordingRoomAuthority,
) -> None:
    try:
        async with _open_websocket(app) as white:
            await white.send_json({"v": 1, "type": "room.create"})
            created = await white.receive_json()
            assert created["type"] == "room.created"
            room_id = UUID(created["room_id"])
            white_token = RoomParticipantToken(created["participant_token"])
            room_code = created["room_code"]
            assert len(room_code) == 6
            assert room_code.isalnum() and room_code.isupper()

            async with _open_websocket(app) as black:
                await black.send_json(
                    {"v": 1, "type": "room.join", "room_code": room_code}
                )
                joined = await black.receive_json()
                assert joined["type"] == "room.joined"
                assert joined["room_id"] == str(room_id)
                black_token = RoomParticipantToken(joined["participant_token"])

                white_initial = await white.receive_json()
                black_initial = await black.receive_json()
                assert white_initial["type"] == black_initial["type"] == "room.snapshot"
                assert white_initial["snapshot"]["ply"] == 0
                assert black_initial["snapshot"]["san_history"] == []

                room = manager._rooms[room_id]
                session = manager._sessions[room.game_session_id]

                def session_state() -> tuple[object, ...]:
                    return (
                        session.board.fen(),
                        session.fen,
                        session.ply,
                        tuple(session.san_history),
                        session.side_to_move,
                    )

                # Forced denial exercises the manager's DENY branch. The
                # wrapper delegates all other decisions to the real producer.
                rejected_state = session_state()
                authority.denied.add(
                    (white_token, RoomMemberOperation.SUBMIT_ROOM_MOVE)
                )
                authority.calls.clear()
                await white.send_json(
                    {
                        "v": 1,
                        "type": "room.move",
                        "from_square": "e2",
                        "to_square": "e4",
                    }
                )
                assert (await white.receive_json())["type"] == "room.move_rejected"
                assert session_state() == rejected_state
                assert authority.calls == [
                    (
                        white_token,
                        RoomMemberOperation.SUBMIT_ROOM_MOVE,
                        RoomMemberOperationDecision.DENY,
                    )
                ]

                authority.denied.clear()
                authority.calls.clear()
                await white.send_json(
                    {
                        "v": 1,
                        "type": "room.move",
                        "from_square": "e2",
                        "to_square": "e5",
                    }
                )
                assert (await white.receive_json())["type"] == "room.move_rejected"
                assert session_state() == rejected_state
                assert authority.calls == [
                    (
                        white_token,
                        RoomMemberOperation.SUBMIT_ROOM_MOVE,
                        RoomMemberOperationDecision.PERMIT,
                    )
                ]

                authority.calls.clear()
                await white.send_json(
                    {
                        "v": 1,
                        "type": "room.move",
                        "from_square": "e2",
                        "to_square": "e4",
                    }
                )
                white_move = await white.receive_json()
                black_move = await black.receive_json()
                assert white_move["type"] == black_move["type"] == "room.snapshot"
                assert white_move["snapshot"]["san_history"] == ["e4"]
                assert black_move["snapshot"]["fen"] == session.fen
                assert session.board.fen() == session.fen
                assert session.side_to_move is ChessColor.BLACK
                assert [call[1] for call in authority.calls] == [
                    RoomMemberOperation.SUBMIT_ROOM_MOVE,
                    RoomMemberOperation.READ_ROOM_STATE,
                    RoomMemberOperation.READ_ROOM_STATE,
                ]
                assert all(
                    call[2] is RoomMemberOperationDecision.PERMIT
                    for call in authority.calls
                )

                # A recipient whose independent READ_ROOM_STATE decision is
                # denied receives no protected snapshot; another permitted
                # recipient still receives the current confirmed state.
                authority.denied.add(
                    (black_token, RoomMemberOperation.READ_ROOM_STATE)
                )
                authority.calls.clear()
                await manager.RelayRoomState(room)
                authorized_relay = await white.receive_json()
                assert authorized_relay["snapshot"]["san_history"] == ["e4"]
                await black.assert_no_message()
                assert authority.calls == [
                    (
                        white_token,
                        RoomMemberOperation.READ_ROOM_STATE,
                        RoomMemberOperationDecision.PERMIT,
                    ),
                    (
                        black_token,
                        RoomMemberOperation.READ_ROOM_STATE,
                        RoomMemberOperationDecision.DENY,
                    ),
                ]
                authority.denied.remove(
                    (black_token, RoomMemberOperation.READ_ROOM_STATE)
                )
                await manager.RelayRoomState(room)
                assert (await white.receive_json())["snapshot"]["ply"] == 1
                assert (await black.receive_json())["snapshot"]["ply"] == 1

                await black.send_json(
                    {
                        "v": 1,
                        "type": "room.move",
                        "from_square": "e7",
                        "to_square": "e5",
                    }
                )
                assert (await black.receive_json())["snapshot"]["san_history"] == [
                    "e4",
                    "e5",
                ]
                assert (await white.receive_json())["snapshot"]["san_history"] == [
                    "e4",
                    "e5",
                ]
                black_state = session_state()
                await white.send_json(
                    {
                        "v": 1,
                        "type": "room.move",
                        "from_square": "a7",
                        "to_square": "a6",
                    }
                )
                assert (await white.receive_json())["type"] == "room.move_rejected"
                assert session_state() == black_state

                async with _open_websocket(app) as outsider:
                    await outsider.send_json(
                        {
                            "v": 1,
                            "type": "room.move",
                            "from_square": "a2",
                            "to_square": "a3",
                        }
                    )
                    assert (await outsider.receive_json())["type"] == "room.move_rejected"
                    assert session_state() == black_state

            # Closing black above starts the configured 60-second timeout.
            # Denied restoration returns no snapshot and retains disconnection;
            # permitted restoration returns current position and history.
            authority.denied.add((black_token, RoomMemberOperation.READ_ROOM_STATE))
            async with _open_websocket(app) as returning_black:
                resume = {
                    "v": 1,
                    "type": "room.resume",
                    "room_id": str(room_id),
                    "participant_token": black_token.value,
                }
                await returning_black.send_json(resume)
                denied = await returning_black.receive_json()
                assert denied == {
                    "v": 1,
                    "type": "room.restore_failed",
                    "room_id": str(room_id),
                    "code": "read_denied",
                }
                assert (
                    room.participants[black_token].connection_state
                    is ParticipantConnectionState.DISCONNECTED
                )

                authority.denied.remove(
                    (black_token, RoomMemberOperation.READ_ROOM_STATE)
                )
                await returning_black.send_json(resume)
                restored_black = await returning_black.receive_json()
                restored_white = await white.receive_json()
                assert restored_black["type"] == restored_white["type"] == "room.snapshot"
                assert restored_black["snapshot"]["san_history"] == ["e4", "e5"]
                assert restored_white["snapshot"]["fen"] == restored_black["snapshot"]["fen"]
                assert (
                    room.participants[black_token].connection_state
                    is ParticipantConnectionState.CONNECTED
                )

            # The successful resume above cancels its first timeout. Closing
            # the restored connection starts a fresh 60-second period; on its
            # real deadline the remaining member receives the forfeit outcome.
            forfeited = await white.receive_json(timeout=65)
            assert forfeited["type"] == "room.snapshot"
            assert forfeited["snapshot"]["status"] == {
                "kind": "disconnect_forfeit",
                "winnerColor": "white",
            }
            assert room.disconnect_forfeit is not None
            assert room.disconnect_forfeit.winner_color is ChessColor.WHITE
            assert session_state() == black_state
    finally:
        # Test-only cleanup cancels temporary timeout tasks instead of waiting
        # sixty seconds; the exercised application deadline remains 60 seconds.
        tasks = tuple(manager._disconnect_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def test_uc033_multiplayer_membership_move_disclosure_and_reconnect() -> None:
    # Queue-backed ASGI events replace only the network socket. The route and
    # endpoint handler match the production registration; production manager,
    # authority producer, and chess session controller perform the operation.
    app, manager, authority = _build_multiplayer_app()
    asyncio.run(_exercise_multiplayer_flow(app, manager, authority))


async def _exercise_restore_failure_contract() -> None:
    app, manager, _ = _build_multiplayer_app()

    async def assert_restore_failure(
        socket: _InProcessWebSocketClient,
        room_id: UUID,
        participant_token: str,
        code: str,
    ) -> None:
        await socket.send_json(
            {
                "v": 1,
                "type": "room.resume",
                "room_id": str(room_id),
                "participant_token": participant_token,
            }
        )
        response = await socket.receive_json()
        assert response == {
            "v": 1,
            "type": "room.restore_failed",
            "room_id": str(room_id),
            "code": code,
        }
        assert not {
            "snapshot",
            "fen",
            "san_history",
            "position",
            "history",
        }.intersection(response)

    try:
        async with _open_websocket(app) as unavailable_requester:
            await assert_restore_failure(
                unavailable_requester,
                uuid4(),
                "unissued-token",
                "room_unavailable",
            )

        async with _open_websocket(app) as first_owner:
            await first_owner.send_json({"v": 1, "type": "room.create"})
            first_created = await first_owner.receive_json()
            assert first_created["type"] == "room.created"
            first_room_id = UUID(first_created["room_id"])
            first_token = first_created["participant_token"]

            await assert_restore_failure(
                first_owner,
                first_room_id,
                "unissued-token",
                "invalid_token",
            )

            async with _open_websocket(app) as second_owner:
                await second_owner.send_json({"v": 1, "type": "room.create"})
                second_created = await second_owner.receive_json()
                assert second_created["type"] == "room.created"
                second_room_id = UUID(second_created["room_id"])

                await assert_restore_failure(
                    second_owner,
                    second_room_id,
                    first_token,
                    "room_mismatch",
                )

        first_room = manager._rooms[first_room_id]
        participant = first_room.participants[RoomParticipantToken(first_token)]
        period = participant.disconnect_period
        assert period is not None
        participant.disconnect_period = replace(
            period,
            deadline_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        )

        async with _open_websocket(app) as expired_requester:
            await assert_restore_failure(
                expired_requester,
                first_room_id,
                first_token,
                "restore_expired",
            )
        assert participant.connection_state is ParticipantConnectionState.DISCONNECTED
    finally:
        tasks = tuple(manager._disconnect_tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def test_uc033_restore_failures_never_disclose_protected_state() -> None:
    asyncio.run(_exercise_restore_failure_contract())


def test_uc033_membership_producer_denies_unbound_participant() -> None:
    producer = RoomMembershipOperationAuthorityProducer()
    member = RoomParticipantBinding(
        participant_token=RoomParticipantToken("member-token"),
        color=ChessColor.WHITE,
        connection_state=ParticipantConnectionState.CONNECTED,
        disconnect_period=None,
    )
    unbound = RoomParticipantBinding(
        participant_token=RoomParticipantToken("unbound-token"),
        color=ChessColor.BLACK,
        connection_state=ParticipantConnectionState.CONNECTED,
        disconnect_period=None,
    )
    room = AuthoritativeMultiplayerRoomAggregate(
        room_id=uuid4(),
        room_code=SixCharacterRoomCode("ABC123"),
        game_session_id=uuid4(),
        participants={member.participant_token: member},
        disconnect_forfeit=None,
    )
    for operation in RoomMemberOperation:
        assert (
            producer.evaluateRoomMemberOperationAuthority(member, room, operation)
            is RoomMemberOperationDecision.PERMIT
        )
        assert (
            producer.evaluateRoomMemberOperationAuthority(unbound, room, operation)
            is RoomMemberOperationDecision.DENY
        )
