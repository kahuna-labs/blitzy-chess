from __future__ import annotations

import asyncio
import secrets
import string
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, TypeVar
from uuid import UUID, uuid4

from fastapi import WebSocket

from backend.app.state_machines import RoomParticipantConnectionStateMachine
from backend.configuration import BackendChessRuntimeConfiguration
from backend.contracts.concurrency import RoomMutationCoordinator
from backend.contracts.room_authority import RoomCodeAdmission, RoomOperationAuthority
from backend.contracts.transport import (
    GameSnapshotTransportPayload,
    MultiplayerRestoreFailureCode,
    MultiplayerWebSocketClientMessage,
    MultiplayerWebSocketServerMessage,
    RoomRestoreFailureValidation,
    RoomSnapshotValidation,
)
from backend.app.game_session import AuthoritativeGameSessionController
from backend.models import (
    AuthoritativeChessGameSessionAggregate,
    AuthoritativeMultiplayerRoomAggregate,
    ChessColor,
    ChessMove,
    ChessSessionStatus,
    ConfirmedChessGameSnapshot,
    DisconnectForfeitOutcome,
    GameSnapshotStatus,
    GameSnapshotStatusKind,
    ParticipantConnectionState,
    ParticipantDisconnectPeriod,
    RoomCodeAdmissionDecision,
    RoomMemberOperation,
    RoomMemberOperationDecision,
    RoomParticipantBinding,
    RoomParticipantToken,
    SixCharacterRoomCode,
)

if TYPE_CHECKING:
    from backend.app.api.websocket_multiplayer import WebSocketEndpointMultiplayer


__all__ = ["MultiplayerRoomManager"]

_T = TypeVar("_T")
_RoomKey = tuple[UUID, RoomParticipantToken]


@dataclass(frozen=True, slots=True)
class _JoinRejected:
    pass


@dataclass(frozen=True, slots=True)
class _JoinAccepted:
    room_id: UUID
    participant_token: RoomParticipantToken


@dataclass(frozen=True, slots=True)
class _RestoreFailed:
    response: RoomRestoreFailureValidation


@dataclass(frozen=True, slots=True)
class _RestorePermitted:
    room: AuthoritativeMultiplayerRoomAggregate
    participant_token: RoomParticipantToken
    snapshot: ConfirmedChessGameSnapshot


class MultiplayerRoomManager:
    """Owns process-local multiplayer rooms and participant lifecycles."""

    def __init__(
        self,
        room_code_admission: RoomCodeAdmission,
        room_operation_authority: RoomOperationAuthority,
        game_session_controller: AuthoritativeGameSessionController,
        configuration: BackendChessRuntimeConfiguration,
        mutation_coordinator: RoomMutationCoordinator,
    ) -> None:
        self._room_code_admission = room_code_admission
        self._room_operation_authority = room_operation_authority
        self._game_session_controller = game_session_controller
        self._configuration = configuration
        self._mutation_coordinator = mutation_coordinator

        self._rooms: dict[UUID, AuthoritativeMultiplayerRoomAggregate] = {}
        self._room_code_to_room: dict[SixCharacterRoomCode, UUID] = {}
        self._sessions: dict[UUID, AuthoritativeChessGameSessionAggregate] = {}
        self._participant_rooms: dict[RoomParticipantToken, UUID] = {}
        self._participant_websockets: dict[RoomParticipantToken, WebSocket] = {}
        self._connection_bindings: dict[
            int,
            tuple[WebSocket, UUID, RoomParticipantToken],
        ] = {}
        self._disconnect_tasks: dict[_RoomKey, asyncio.Task[None]] = {}
        self._disconnect_task_periods: dict[_RoomKey, UUID] = {}
        self._websocket_endpoint: WebSocketEndpointMultiplayer | None = None

    def bind_websocket_endpoint(
        self,
        endpoint: WebSocketEndpointMultiplayer,
    ) -> None:
        """Complete the manager/endpoint cycle after both participants exist."""
        self._websocket_endpoint = endpoint

    async def _run_room_mutation(
        self,
        room_id: UUID,
        operation: Callable[[], Awaitable[_T]],
    ) -> _T:
        return await self._mutation_coordinator.run_serialized(room_id, operation)

    @staticmethod
    def _websocket_context(connection_context: object) -> WebSocket:
        if not isinstance(connection_context, WebSocket):
            raise TypeError("The server-recognized connection context must be a WebSocket.")
        return connection_context

    def _bind_connection(
        self,
        websocket: WebSocket,
        room_id: UUID,
        participant_token: RoomParticipantToken,
    ) -> None:
        self._connection_bindings[id(websocket)] = (
            websocket,
            room_id,
            participant_token,
        )
        self._participant_websockets[participant_token] = websocket

    def _binding_for_connection(
        self,
        connection_context: object,
    ) -> tuple[
        AuthoritativeMultiplayerRoomAggregate,
        RoomParticipantBinding,
    ] | None:
        websocket = self._websocket_context(connection_context)
        connection_binding = self._connection_bindings.get(id(websocket))
        if connection_binding is None or connection_binding[0] is not websocket:
            return None

        _, room_id, participant_token = connection_binding
        room = self._rooms.get(room_id)
        if room is None:
            return None

        participant = room.participants.get(participant_token)
        if participant is None:
            return None

        return room, participant

    def _require_websocket_endpoint(self) -> WebSocketEndpointMultiplayer:
        endpoint = self._websocket_endpoint
        if endpoint is None:
            raise RuntimeError("The multiplayer WebSocket endpoint is not bound.")
        return endpoint

    def _generate_room_code(self) -> SixCharacterRoomCode:
        alphabet = string.ascii_uppercase + string.digits
        while True:
            candidate = SixCharacterRoomCode(
                "".join(secrets.choice(alphabet) for _ in range(6))
            )
            if candidate not in self._room_code_to_room:
                return candidate

    def _create_multiplayer_session(
        self,
    ) -> AuthoritativeChessGameSessionAggregate:
        return self._game_session_controller.create_multiplayer_session()

    async def createRoom(
        self,
        connection_context: object,
    ) -> MultiplayerWebSocketServerMessage:
        # 
        websocket = self._websocket_context(connection_context)
        room_code = self._generate_room_code()

        if room_code in self._room_code_to_room:
            return {"v": 1, "type": "room.operation_failed"}

        session = self._create_multiplayer_session()
        room_id = uuid4()
        participant_token = RoomParticipantToken(value=str(uuid4()))
        creator = RoomParticipantBinding(
            participant_token=participant_token,
            color=ChessColor.WHITE,
            connection_state=ParticipantConnectionState.CONNECTED,
            disconnect_period=None,
        )
        room = AuthoritativeMultiplayerRoomAggregate(
            room_id=room_id,
            room_code=room_code,
            game_session_id=session.session_id,
            participants={participant_token: creator},
            disconnect_forfeit=None,
        )

        self._sessions[session.session_id] = session
        self._rooms[room_id] = room
        self._room_code_to_room[room_code] = room_id
        self._participant_rooms[participant_token] = room_id
        self._bind_connection(websocket, room_id, participant_token)

        return {
            "v": 1,
            "type": "room.created",
            "room_id": str(room_id),
            "room_code": room_code.value,
            "participant_token": participant_token.value,
        }

    async def JoinRoomAdmission(
        self,
        room_code: str,
        connection_context: object,
    ) -> object:
        # 
        websocket = self._websocket_context(connection_context)
        if len(room_code) != 6:
            return _JoinRejected()

        requested_code = SixCharacterRoomCode(room_code)
        decision = self._room_code_admission.EvaluateRoomCodeAdmission(
            requested_code,
            self._room_code_to_room,
        )
        if decision is RoomCodeAdmissionDecision.DENY:
            return _JoinRejected()

        room_id = self._room_code_to_room.get(requested_code)
        if room_id is None:
            return _JoinRejected()
        room = self._rooms.get(room_id)
        if room is None:
            return _JoinRejected()

        async def admit() -> _JoinAccepted | _JoinRejected:
            if len(room.participants) >= 2:
                return _JoinRejected()

            occupied_colors = {
                participant.color for participant in room.participants.values()
            }
            color = (
                ChessColor.WHITE
                if ChessColor.WHITE not in occupied_colors
                else ChessColor.BLACK
            )
            participant_token = RoomParticipantToken(value=str(uuid4()))
            participant = RoomParticipantBinding(
                participant_token=participant_token,
                color=color,
                connection_state=ParticipantConnectionState.CONNECTED,
                disconnect_period=None,
            )
            room.participants[participant_token] = participant
            self._participant_rooms[participant_token] = room.room_id
            self._bind_connection(websocket, room.room_id, participant_token)
            return _JoinAccepted(
                room_id=room.room_id,
                participant_token=participant_token,
            )

        return await self._run_room_mutation(room.room_id, admit)

    def completeJoinAdmission(
        self,
        admission_result: object,
    ) -> MultiplayerWebSocketServerMessage:
        # 
        if isinstance(admission_result, _JoinRejected):
            return {"v": 1, "type": "room.operation_failed"}
        if not isinstance(admission_result, _JoinAccepted):
            raise TypeError("The join admission result has an undeclared shape.")

        return {
            "v": 1,
            "type": "room.joined",
            "room_id": str(admission_result.room_id),
            "participant_token": admission_result.participant_token.value,
        }

    async def RelayJoinedRoomState(self, connection_context: object) -> None:
        """Relay a newly joined participant's state after its join result is sent."""
        bound = self._binding_for_connection(connection_context)
        if bound is None:
            return

        room, _ = bound
        await self.RelayRoomState(room)

    async def CoordinateRoomMove(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
        participant: RoomParticipantBinding,
        move: ChessMove,
    ) -> MultiplayerWebSocketServerMessage:
        # 
        async def commit() -> ConfirmedChessGameSnapshot | None:
            if self._rooms.get(room.room_id) is not room:
                return None

            room_participant = room.participants.get(participant.participant_token)
            if (
                room_participant is None
                or room_participant != participant
                or participant.connection_state
                is not ParticipantConnectionState.CONNECTED
            ):
                return None

            move_decision = (
                self._room_operation_authority.evaluateRoomMemberOperationAuthority(
                    participant,
                    room,
                    RoomMemberOperation.SUBMIT_ROOM_MOVE,
                )
            )
            if move_decision is not RoomMemberOperationDecision.PERMIT:
                return None

            session = self._sessions[room.game_session_id]
            if participant.color is not session.side_to_move:
                return None

            return self._game_session_controller.process_submitted_move(
                session,
                move,
            )

        snapshot = await self._run_room_mutation(room.room_id, commit)
        if snapshot is None:
            return {"v": 1, "type": "room.move_rejected"}

        requester_can_read = await self._relay_snapshot(
            room,
            snapshot,
            requester_token=participant.participant_token,
        )
        if not requester_can_read:
            # TODO: transport has no response for a committed move whose
            # requester is denied READ_ROOM_STATE; see backend/contracts/transport.py.
            return {"v": 1, "type": "room.operation_failed"}

        return self._room_snapshot_message(room.room_id, snapshot)

    async def dispatchRoomOperation(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
        participant: RoomParticipantBinding,
        move: ChessMove,
    ) -> MultiplayerWebSocketServerMessage:
        return await self.CoordinateRoomMove(room, participant, move)

    async def processRoomMessage(
        self,
        message: MultiplayerWebSocketClientMessage,
        connection_context: object,
    ) -> MultiplayerWebSocketServerMessage:
        # 
        websocket = self._websocket_context(connection_context)
        if message["type"] == "room.create":
            return await self.createRoom(websocket)

        if message["type"] == "room.join":
            admission_result = await self.JoinRoomAdmission(
                message["room_code"],
                websocket,
            )
            return self.completeJoinAdmission(admission_result)

        if message["type"] == "room.move":
            bound = self._binding_for_connection(websocket)
            if bound is None:
                return {"v": 1, "type": "room.move_rejected"}
            room, participant = bound
            if "promotion" in message:
                move = ChessMove(
                    from_square=message["from_square"],
                    to_square=message["to_square"],
                    promotion=message["promotion"],
                )
            else:
                move = ChessMove(
                    from_square=message["from_square"],
                    to_square=message["to_square"],
                )
            return await self.dispatchRoomOperation(room, participant, move)

        requested_room_id = message["room_id"]
        try:
            room_id = UUID(requested_room_id)
        except ValueError:
            return self._restore_failure(
                requested_room_id,
                "room_unavailable",
            )

        return await self.RestoreReconnectState(
            room_id,
            RoomParticipantToken(value=message["participant_token"]),
            websocket,
        )

    async def _relay_snapshot(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
        snapshot: ConfirmedChessGameSnapshot,
        requester_token: RoomParticipantToken | None = None,
    ) -> bool:
        requester_can_read = requester_token is None
        for participant in room.participants.values():
            if (
                participant.connection_state
                is not ParticipantConnectionState.CONNECTED
            ):
                continue

            decision = (
                self._room_operation_authority.evaluateRoomMemberOperationAuthority(
                    participant,
                    room,
                    RoomMemberOperation.READ_ROOM_STATE,
                )
            )
            if decision is not RoomMemberOperationDecision.PERMIT:
                continue

            if participant.participant_token == requester_token:
                requester_can_read = True
                continue

            websocket = self._participant_websockets[
                participant.participant_token
            ]
            endpoint = self._require_websocket_endpoint()
            await endpoint.sendRoomSnapshot(websocket, room.room_id, snapshot)

        return requester_can_read

    async def RelayRoomState(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
    ) -> None:
        # 
        session = self._sessions[room.game_session_id]
        game_snapshot = self._confirmed_session_snapshot(session)
        room_snapshot = self.buildRoomSnapshot(room, game_snapshot)
        await self._relay_snapshot(room, room_snapshot)

    async def handleParticipantDisconnect(
        self,
        connection_context: object,
    ) -> None:
        # 
        websocket = self._websocket_context(connection_context)
        connection_binding = self._connection_bindings.get(id(websocket))
        if connection_binding is None or connection_binding[0] is not websocket:
            return

        _, room_id, participant_token = connection_binding

        async def mark() -> ParticipantDisconnectPeriod | None:
            return self.markParticipantDisconnected(websocket)

        period = await self._run_room_mutation(room_id, mark)
        if period is not None:
            self.scheduleDisconnectTimeout(room_id, participant_token, period)

    def markParticipantDisconnected(
        self,
        connection_context: object,
    ) -> ParticipantDisconnectPeriod | None:
        # 
        bound = self._binding_for_connection(connection_context)
        if bound is None:
            return None

        room, participant = bound
        if participant.connection_state is ParticipantConnectionState.DISCONNECTED:
            return participant.disconnect_period

        next_state = RoomParticipantConnectionStateMachine.transition(
            participant.connection_state,
            ParticipantConnectionState.DISCONNECTED,
        )
        started_at = datetime.now(timezone.utc)
        period = ParticipantDisconnectPeriod(
            period_id=uuid4(),
            started_at=started_at,
            deadline_at=started_at
            + timedelta(
                seconds=self._configuration.multiplayer_disconnect_timeout_seconds
            ),
        )
        participant.connection_state = next_state
        participant.disconnect_period = period

        websocket = self._websocket_context(connection_context)
        self._connection_bindings.pop(id(websocket))
        self._participant_websockets.pop(participant.participant_token)
        return period

    def scheduleDisconnectTimeout(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        disconnect_period: ParticipantDisconnectPeriod,
    ) -> asyncio.Task[None]:
        # 
        key = (room_id, participant_token)
        existing_task = self._disconnect_tasks.get(key)
        existing_period_id = self._disconnect_task_periods.get(key)
        if (
            existing_period_id == disconnect_period.period_id
            and existing_task is not None
            and not existing_task.done()
        ):
            return existing_task

        task = asyncio.create_task(
            self.runDisconnectTimeout(
                room_id,
                participant_token,
                disconnect_period,
            )
        )
        self._disconnect_tasks[key] = task
        self._disconnect_task_periods[key] = disconnect_period.period_id
        return task

    async def runDisconnectTimeout(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        disconnect_period: ParticipantDisconnectPeriod,
    ) -> None:
        current_task = asyncio.current_task()
        if current_task is None:
            raise RuntimeError("Disconnect timeout must run in an asyncio task.")
        await self.waitForDisconnectTimeout(
            room_id,
            participant_token,
            disconnect_period,
            current_task,
        )

    async def waitForDisconnectTimeout(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        disconnect_period: ParticipantDisconnectPeriod,
        task: asyncio.Task[None],
    ) -> None:
        # 
        await asyncio.sleep(
            self._configuration.multiplayer_disconnect_timeout_seconds
        )
        await self.handleDisconnectTimeoutWake(
            room_id,
            participant_token,
            task,
        )

    async def cancelOrSupersedeDisconnectTimeout(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        connection_context: object,
    ) -> bool:
        # 
        websocket = self._websocket_context(connection_context)
        room = self._rooms.get(room_id)
        if room is None:
            return False

        async def resume() -> bool:
            participant = room.participants.get(participant_token)
            if participant is None:
                return False
            if not self._restoration_window_is_open(participant):
                return False
            self._resume_participant(
                room,
                participant,
                websocket,
            )
            return True

        return await self._run_room_mutation(room_id, resume)

    async def handleDisconnectTimeoutWake(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        task: asyncio.Task[None],
    ) -> None:
        # 
        room = self._rooms.get(room_id)
        if room is None:
            return

        key = (room_id, participant_token)

        async def record_if_current() -> DisconnectForfeitOutcome | None:
            if self._disconnect_tasks.get(key) is not task:
                return None

            period_id = self._disconnect_task_periods[key]
            self._disconnect_tasks.pop(key)
            self._disconnect_task_periods.pop(key)
            return self._record_disconnect_forfeit_unlocked(
                room,
                participant_token,
                period_id,
            )

        outcome = await self._run_room_mutation(room_id, record_if_current)
        if outcome is not None:
            await self.RelayRoomState(room)

    async def RestoreReconnectState(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        connection_context: object,
    ) -> MultiplayerWebSocketServerMessage:
        # 
        websocket = self._websocket_context(connection_context)

        async def restore() -> _RestoreFailed | _RestorePermitted:
            room = self._rooms.get(room_id)
            if room is None:
                return _RestoreFailed(
                    self._restore_failure(str(room_id), "room_unavailable")
                )

            bound_room_id = self._participant_rooms.get(participant_token)
            if bound_room_id is None:
                return _RestoreFailed(
                    self._restore_failure(str(room_id), "invalid_token")
                )
            if bound_room_id != room_id:
                return _RestoreFailed(
                    self._restore_failure(str(room_id), "room_mismatch")
                )

            participant = room.participants[participant_token]
            if not self._restoration_window_is_open(participant):
                return _RestoreFailed(
                    self._restore_failure(str(room_id), "restore_expired")
                )

            decision = (
                self._room_operation_authority.evaluateRoomMemberOperationAuthority(
                    participant,
                    room,
                    RoomMemberOperation.READ_ROOM_STATE,
                )
            )
            if decision is not RoomMemberOperationDecision.PERMIT:
                return _RestoreFailed(
                    self._restore_failure(str(room_id), "read_denied")
                )

            self._resume_participant(room, participant, websocket)
            session = self._sessions[room.game_session_id]
            snapshot = self.buildRoomSnapshot(
                room,
                self._confirmed_session_snapshot(session),
            )
            return _RestorePermitted(
                room=room,
                participant_token=participant_token,
                snapshot=snapshot,
            )

        result = await self._run_room_mutation(room_id, restore)
        if isinstance(result, _RestoreFailed):
            return result.response

        await self._relay_snapshot(
            result.room,
            result.snapshot,
            requester_token=result.participant_token,
        )
        return self._room_snapshot_message(room_id, result.snapshot)

    def _restoration_window_is_open(
        self,
        participant: RoomParticipantBinding,
    ) -> bool:
        period = participant.disconnect_period
        return (
            participant.connection_state
            is ParticipantConnectionState.DISCONNECTED
            and period is not None
            and datetime.now(timezone.utc) < period.deadline_at
        )

    def _resume_participant(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
        participant: RoomParticipantBinding,
        websocket: WebSocket,
    ) -> None:
        next_state = RoomParticipantConnectionStateMachine.transition(
            participant.connection_state,
            ParticipantConnectionState.CONNECTED,
        )
        participant.connection_state = next_state
        participant.disconnect_period = None

        key = (room.room_id, participant.participant_token)
        task = self._disconnect_tasks.pop(key, None)
        self._disconnect_task_periods.pop(key, None)
        if task is not None:
            task.cancel()

        self._bind_connection(
            websocket,
            room.room_id,
            participant.participant_token,
        )

    async def recordDisconnectForfeit(
        self,
        room_id: UUID,
        participant_token: RoomParticipantToken,
        disconnect_period_id: UUID,
    ) -> DisconnectForfeitOutcome | None:
        # 
        room = self._rooms.get(room_id)
        if room is None:
            return None

        async def record() -> DisconnectForfeitOutcome | None:
            return self._record_disconnect_forfeit_unlocked(
                room,
                participant_token,
                disconnect_period_id,
            )

        outcome = await self._run_room_mutation(room_id, record)
        if outcome is not None:
            await self.RelayRoomState(room)
        return outcome

    def _record_disconnect_forfeit_unlocked(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
        participant_token: RoomParticipantToken,
        disconnect_period_id: UUID,
    ) -> DisconnectForfeitOutcome | None:
        if room.disconnect_forfeit is not None:
            return None

        disconnected_participant = room.participants.get(participant_token)
        if disconnected_participant is None:
            return None

        period = disconnected_participant.disconnect_period
        if (
            disconnected_participant.connection_state
            is not ParticipantConnectionState.DISCONNECTED
            or period is None
            or period.period_id != disconnect_period_id
        ):
            return None

        session = self._sessions[room.game_session_id]
        if session.status is not ChessSessionStatus.ACTIVE:
            return None

        connected_participants = tuple(
            participant
            for participant in room.participants.values()
            if participant.connection_state is ParticipantConnectionState.CONNECTED
        )
        if not connected_participants:
            return None

        outcome = DisconnectForfeitOutcome(
            winner_color=connected_participants[0].color,
        )
        room.disconnect_forfeit = outcome
        return outcome

    def _confirmed_session_snapshot(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> ConfirmedChessGameSnapshot:
        status_kinds = {
            ChessSessionStatus.ACTIVE: GameSnapshotStatusKind.ACTIVE,
            ChessSessionStatus.CHECKMATE: GameSnapshotStatusKind.CHECKMATE,
            ChessSessionStatus.STALEMATE: GameSnapshotStatusKind.STALEMATE,
            ChessSessionStatus.DRAW: GameSnapshotStatusKind.DRAW,
            ChessSessionStatus.RESIGNATION: GameSnapshotStatusKind.RESIGNATION,
        }
        return ConfirmedChessGameSnapshot(
            session_id=session.session_id,
            ply=session.ply,
            fen=session.fen,
            san_history=tuple(session.san_history),
            last_move=session.last_move,
            side_to_move=session.side_to_move,
            status=GameSnapshotStatus(kind=status_kinds[session.status]),
        )

    def buildRoomSnapshot(
        self,
        room: AuthoritativeMultiplayerRoomAggregate,
        game_snapshot: ConfirmedChessGameSnapshot,
    ) -> ConfirmedChessGameSnapshot:
        # 
        disconnect_forfeit = room.disconnect_forfeit
        if disconnect_forfeit is None:
            return game_snapshot

        return ConfirmedChessGameSnapshot(
            session_id=game_snapshot.session_id,
            ply=game_snapshot.ply,
            fen=game_snapshot.fen,
            san_history=game_snapshot.san_history,
            last_move=game_snapshot.last_move,
            side_to_move=game_snapshot.side_to_move,
            status=GameSnapshotStatus(
                kind=GameSnapshotStatusKind.DISCONNECT_FORFEIT,
                winner_color=disconnect_forfeit.winner_color,
            ),
        )

    @staticmethod
    def _room_snapshot_message(
        room_id: UUID,
        snapshot: ConfirmedChessGameSnapshot,
    ) -> RoomSnapshotValidation:
        status_kind = snapshot.status.kind
        if status_kind is GameSnapshotStatusKind.ACTIVE:
            status: dict[str, object] = {"kind": "active"}
        elif status_kind is GameSnapshotStatusKind.CHECKMATE:
            status = {"kind": "checkmate"}
        elif status_kind is GameSnapshotStatusKind.STALEMATE:
            status = {"kind": "stalemate"}
        elif status_kind is GameSnapshotStatusKind.DRAW:
            status = {"kind": "draw"}
        elif status_kind is GameSnapshotStatusKind.RESIGNATION:
            status = {"kind": "resignation"}
        else:
            winner_color = snapshot.status.winner_color
            if winner_color is None:
                raise ValueError(
                    "A disconnect-forfeit snapshot requires a winner color."
                )
            status = {
                "kind": "disconnect_forfeit",
                "winnerColor": winner_color,
            }

        if snapshot.last_move is None:
            last_move: dict[str, object] | None = None
        elif snapshot.last_move.promotion is None:
            last_move = {
                "fromSquare": snapshot.last_move.from_square,
                "toSquare": snapshot.last_move.to_square,
            }
        else:
            last_move = {
                "fromSquare": snapshot.last_move.from_square,
                "toSquare": snapshot.last_move.to_square,
                "promotion": snapshot.last_move.promotion,
            }

        payload = GameSnapshotTransportPayload(
            session_id=str(snapshot.session_id),
            ply=snapshot.ply,
            fen=snapshot.fen,
            san_history=snapshot.san_history,
            last_move=last_move,  # type: ignore[typeddict-item]
            side_to_move=snapshot.side_to_move,
            status=status,  # type: ignore[typeddict-item]
        )
        return RoomSnapshotValidation(
            v=1,
            type="room.snapshot",
            room_id=str(room_id),
            snapshot=payload,
        )

    @staticmethod
    def _restore_failure(
        room_id: str,
        code: MultiplayerRestoreFailureCode,
    ) -> RoomRestoreFailureValidation:
        return {
            "v": 1,
            "type": "room.restore_failed",
            "room_id": room_id,
            "code": code,
        }


# 
