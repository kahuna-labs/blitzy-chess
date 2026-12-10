from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional, cast
from uuid import UUID

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

from backend.contracts.transport import (
    GameSnapshotTransportPayload,
    MultiplayerRestoreFailureCode,
    MultiplayerWebSocketClientMessage,
    MultiplayerWebSocketServerMessage,
    RoomRestoreFailureValidation,
    RoomSnapshotValidation,
)
from backend.models import (
    ConfirmedChessGameSnapshot,
    GameSnapshotStatusKind,
    PromotionPiece,
    RoomParticipantToken,
    SixCharacterRoomCode,
)

if TYPE_CHECKING:
    from backend.app.multiplayer.room_manager import MultiplayerRoomManager


__all__ = ["WebSocketEndpointMultiplayer"]


class WebSocketEndpointMultiplayer:
    """Transport adapter for version-1 multiplayer WebSocket messages."""

    def __init__(self, room_manager: MultiplayerRoomManager) -> None:
        self._room_manager = room_manager
        room_manager.bind_websocket_endpoint(self)

    @staticmethod
    def _require_string(message: dict[str, object], key: str) -> str:
        value = message[key]
        if not isinstance(value, str):
            raise ValueError(f"Multiplayer field {key!r} must be a string.")
        return value

    @staticmethod
    def _require_exact_fields(
        message: dict[str, object],
        required: frozenset[str],
        optional: frozenset[str] = frozenset(),
    ) -> None:
        fields = set(message)
        if not required.issubset(fields) or not fields.issubset(required | optional):
            raise ValueError("The multiplayer message does not match its version-1 shape.")

    @classmethod
    def _validate_client_message(
        cls,
        payload: object,
    ) -> MultiplayerWebSocketClientMessage:
        if not isinstance(payload, dict) or any(
            not isinstance(key, str) for key in payload
        ):
            raise ValueError("A multiplayer message must be a JSON object.")

        message = cast(dict[str, object], payload)
        version = message.get("v")
        if type(version) is not int or version != 1:
            raise ValueError("The multiplayer message version must be 1.")

        message_type = cls._require_string(message, "type")

        if message_type == "room.create":
            cls._require_exact_fields(message, frozenset({"v", "type"}))
            return {"v": 1, "type": "room.create"}

        if message_type == "room.join":
            cls._require_exact_fields(
                message,
                frozenset({"v", "type", "room_code"}),
            )
            return {
                "v": 1,
                "type": "room.join",
                "room_code": cls._require_string(message, "room_code"),
            }

        if message_type == "room.move":
            cls._require_exact_fields(
                message,
                frozenset({"v", "type", "from_square", "to_square"}),
                frozenset({"promotion"}),
            )
            from_square = cls._require_string(message, "from_square")
            to_square = cls._require_string(message, "to_square")
            if "promotion" not in message:
                return {
                    "v": 1,
                    "type": "room.move",
                    "from_square": from_square,
                    "to_square": to_square,
                }

            promotion = PromotionPiece(cls._require_string(message, "promotion"))
            return {
                "v": 1,
                "type": "room.move",
                "from_square": from_square,
                "to_square": to_square,
                "promotion": promotion,
            }

        if message_type == "room.resume":
            cls._require_exact_fields(
                message,
                frozenset({"v", "type", "room_id", "participant_token"}),
            )
            return {
                "v": 1,
                "type": "room.resume",
                "room_id": cls._require_string(message, "room_id"),
                "participant_token": cls._require_string(
                    message,
                    "participant_token",
                ),
            }

        raise ValueError(f"Unsupported multiplayer message type: {message_type!r}")

    @staticmethod
    def _server_connection_context(websocket: WebSocket) -> WebSocket:
        # The concrete manager binds membership to the active server WebSocket.
        return websocket

    async def _dispatch_validated_message(
        self,
        websocket: WebSocket,
        message: MultiplayerWebSocketClientMessage,
        connection_context: object,
    ) -> None:
        context = self._server_connection_context(websocket)
        if connection_context is not context:
            raise TypeError("The connection context must be the active WebSocket.")

        result = await self._room_manager.processRoomMessage(message, context)
        await self.sendRoomResult(websocket, result)
        if message["type"] == "room.join" and result["type"] == "room.joined":
            await self._room_manager.RelayJoinedRoomState(context)

    # 
    async def handle_message(
        self,
        websocket: WebSocket,
        message: MultiplayerWebSocketClientMessage,
        connection_context: object,
    ) -> None:
        validated_message = self._validate_client_message(message)
        await self._dispatch_validated_message(
            websocket,
            validated_message,
            connection_context,
        )

    async def send_response(
        self,
        websocket: WebSocket,
        response: MultiplayerWebSocketServerMessage,
    ) -> None:
        await self.sendRoomResult(websocket, response)

    async def dispatch_message(
        self,
        websocket: WebSocket,
        message: MultiplayerWebSocketClientMessage,
        connection_context: object,
    ) -> None:
        await self.handle_message(websocket, message, connection_context)

    async def send_operation_result(
        self,
        websocket: WebSocket,
        result: MultiplayerWebSocketServerMessage,
    ) -> None:
        await self.sendRoomResult(websocket, result)

    async def receive_message(
        self,
        websocket: WebSocket,
        connection_context: object,
    ) -> None:
        while True:
            raw_message = await websocket.receive_json()
            message = self._validate_client_message(raw_message)
            await self._dispatch_validated_message(
                websocket,
                message,
                connection_context,
            )

    # 
    async def handleConnection(self, websocket: WebSocket) -> None:
        await websocket.accept()
        connection_context = self._server_connection_context(websocket)
        try:
            await self.receive_message(websocket, connection_context)
        except WebSocketDisconnect:
            await self.handleDisconnect(websocket, connection_context)

    # 
    async def dispatchVersion1Message(
        self,
        websocket: WebSocket,
        message: MultiplayerWebSocketClientMessage,
        connection_context: object,
    ) -> None:
        await self.handle_message(websocket, message, connection_context)

    async def handleVersion1Message(
        self,
        websocket: WebSocket,
        message: MultiplayerWebSocketClientMessage,
        connection_context: object,
    ) -> None:
        await self.dispatchVersion1Message(
            websocket,
            message,
            connection_context,
        )

    async def sendRoomRestoreResult(
        self,
        websocket: WebSocket,
        result: MultiplayerWebSocketServerMessage,
    ) -> None:
        await self.sendRoomResult(websocket, result)

    # 
    async def sendRoomSnapshot(
        self,
        websocket: WebSocket,
        room_id: UUID,
        snapshot: ConfirmedChessGameSnapshot,
    ) -> None:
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

        payload = cast(
            GameSnapshotTransportPayload,
            {
                "session_id": str(snapshot.session_id),
                "ply": snapshot.ply,
                "fen": snapshot.fen,
                "san_history": snapshot.san_history,
                "last_move": last_move,
                "side_to_move": snapshot.side_to_move,
                "status": status,
            },
        )
        response: RoomSnapshotValidation = {
            "v": 1,
            "type": "room.snapshot",
            "room_id": str(room_id),
            "snapshot": payload,
        }
        await self.sendRoomResult(websocket, response)

    async def sendRoomResult(
        self,
        websocket: WebSocket,
        result: MultiplayerWebSocketServerMessage,
    ) -> None:
        await websocket.send_json(result)

    # 
    async def sendRoomOperationResult(
        self,
        websocket: WebSocket,
        succeeded: bool,
        room_id: Optional[UUID],
        room_code: Optional[SixCharacterRoomCode],
        participant_token: Optional[RoomParticipantToken],
    ) -> None:
        if not succeeded:
            await self.sendRoomResult(
                websocket,
                {"v": 1, "type": "room.operation_failed"},
            )
            return

        if room_id is None or room_code is None or participant_token is None:
            raise ValueError("A successful room creation requires all result values.")

        validated_room_code = SixCharacterRoomCode(room_code.value)
        await self.sendRoomResult(
            websocket,
            {
                "v": 1,
                "type": "room.created",
                "room_id": str(room_id),
                "room_code": validated_room_code.value,
                "participant_token": participant_token.value,
            },
        )

    # 
    async def sendJoinAdmissionResult(
        self,
        websocket: WebSocket,
        joined: bool,
        room_id: Optional[UUID],
        participant_token: Optional[RoomParticipantToken],
    ) -> None:
        if not joined:
            await self.sendRoomResult(
                websocket,
                {"v": 1, "type": "room.operation_failed"},
            )
            return

        if room_id is None or participant_token is None:
            raise ValueError("A successful join requires a room ID and participant token.")

        await self.sendRoomResult(
            websocket,
            {
                "v": 1,
                "type": "room.joined",
                "room_id": str(room_id),
                "participant_token": participant_token.value,
            },
        )

    # 
    async def sendRoomMoveRejection(self, websocket: WebSocket) -> None:
        await self.sendRoomResult(
            websocket,
            {"v": 1, "type": "room.move_rejected"},
        )

    # 
    async def sendRestoreFailure(
        self,
        websocket: WebSocket,
        room_id: UUID,
        code: Literal[
            "invalid_token",
            "room_unavailable",
            "room_mismatch",
            "restore_expired",
            "read_denied",
        ],
    ) -> None:
        allowed_codes: tuple[MultiplayerRestoreFailureCode, ...] = (
            "invalid_token",
            "room_unavailable",
            "room_mismatch",
            "restore_expired",
            "read_denied",
        )
        if code not in allowed_codes:
            raise ValueError("The restoration failure code is not declared.")

        response: RoomRestoreFailureValidation = {
            "v": 1,
            "type": "room.restore_failed",
            "room_id": str(room_id),
            "code": code,
        }
        await self.sendRoomResult(websocket, response)

    # 
    async def handleDisconnect(
        self,
        websocket: WebSocket,
        connection_context: object,
    ) -> None:
        context = self._server_connection_context(websocket)
        if connection_context is not context:
            raise TypeError("The connection context must be the active WebSocket.")
        await self._room_manager.handleParticipantDisconnect(context)


# 
