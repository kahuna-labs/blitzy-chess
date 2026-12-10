from __future__ import annotations

from collections.abc import Mapping
from contextvars import ContextVar
from typing import cast
from uuid import UUID

from fastapi import WebSocket
from starlette.websockets import WebSocketDisconnect

from backend.contracts.dependency_injection import (
    IAuthoritativeGameSessionController,
)
from backend.app.transport_contracts import (
    GameWebSocketClientMessage,
    GameWebSocketServerMessage,
    GameSnapshotTransportPayload,
)
from backend.models import (
    AiDifficultyTier,
    ChessMove,
    ConfirmedChessGameSnapshot,
    GameSnapshotStatusKind,
    PromotionPiece,
)


__all__ = ["WebSocketEndpointGame"]


class WebSocketEndpointGame:
    """Receives and sends game-contract JSON frames on the game WebSocket."""

    def __init__(self) -> None:
        self._session_controller: IAuthoritativeGameSessionController | None = None
        self._active_connection: ContextVar[WebSocket | None] = ContextVar(
            f"game_websocket_connection_{id(self)}",
            default=None,
        )
        self._active_session_id: ContextVar[UUID | None] = ContextVar(
            f"game_websocket_session_{id(self)}",
            default=None,
        )

    @property
    def _controller(self) -> IAuthoritativeGameSessionController:
        controller = self._session_controller
        if controller is None:
            raise RuntimeError(
                "The authoritative game-session controller has not been bound."
            )
        return controller

    async def handleConnection(self, websocket: WebSocket) -> None:
        """Accept the connection and process JSON frames until it disconnects."""
        await websocket.accept()
        connection_token = self._active_connection.set(websocket)
        session_token = self._active_session_id.set(None)
        try:
            while True:
                await self.receive_game_message(websocket)
        except WebSocketDisconnect:
            return
        finally:
            self._active_session_id.reset(session_token)
            self._active_connection.reset(connection_token)

    async def receive_game_message(self, websocket: WebSocket) -> None:
        """Receive one JSON frame and dispatch its declared game message."""
        raw_message: object = await websocket.receive_json()
        if not isinstance(raw_message, Mapping):
            raise ValueError("A game WebSocket message must be a JSON object.")
        await self.handle_message(websocket, raw_message)

    async def handle_message(
        self,
        websocket: WebSocket,
        message: Mapping[str, object],
    ) -> None:
        """Validate a JSON mapping against the declared client-message union."""
        decoded = self._decode_client_message(message)
        await self._dispatch_decoded_message(websocket, decoded)

    async def dispatch_game_message(
        self,
        websocket: WebSocket,
        message: Mapping[str, object],
    ) -> None:
        """Decode and dispatch one declared game operation."""
        decoded = self._decode_client_message(message)
        await self._dispatch_decoded_message(websocket, decoded)

    async def _dispatch_decoded_message(
        self,
        websocket: WebSocket,
        message: GameWebSocketClientMessage,
    ) -> None:
        if message["type"] == "start":
            await self.dispatch_start(websocket, message)
            return

        if message["type"] == "move":
            await self.dispatch_move(websocket, message)
            return

        if message["type"] == "resign":
            await self.dispatchGameMessage(websocket, message)
            return

        await self._dispatch_self_play_advance(message)

    async def dispatch_start(
        self,
        websocket: WebSocket,
        message: GameWebSocketClientMessage,
    ) -> None:
        if message["type"] != "start":
            raise ValueError("dispatch_start requires a start message.")

        await self._controller.start_session(message["tier"])

    async def dispatch_move(
        self,
        websocket: WebSocket,
        message: GameWebSocketClientMessage,
    ) -> None:
        """Convert a declared move message and delegate it to the controller."""
        decoded = self._decode_client_message(message)
        if decoded["type"] != "move":
            raise ValueError("dispatch_move requires a move message.")

        session_id = UUID(decoded["session_id"])
        if self._active_session_id.get() != session_id:
            await self.send_response(
                websocket,
                cast(GameWebSocketServerMessage, {"type": "move_rejected"}),
            )
            return

        session = self._controller.get_session(session_id)
        if session is None:
            await self.send_response(
                websocket,
                cast(GameWebSocketServerMessage, {"type": "move_rejected"}),
            )
            return

        move = ChessMove(
            from_square=decoded["from_square"],
            to_square=decoded["to_square"],
            promotion=decoded.get("promotion"),
        )
        await self._controller.process_ai_game_move(session, move)

    async def dispatchGameMessage(
        self,
        websocket: WebSocket,
        message: GameWebSocketClientMessage,
    ) -> None:
        """Dispatch the declared connection-scoped resignation operation."""
        decoded = self._decode_client_message(message)
        if decoded["type"] != "resign":
            raise ValueError("dispatchGameMessage requires a resign message.")

        session_id = self._active_session_id.get()
        if session_id is None:
            raise ValueError(
                "The game connection has no controller-owned session."
            )

        session = self._controller.get_session(session_id)
        if session is None:
            raise ValueError(
                "The game connection session is no longer controller-owned."
            )

        if self._controller.processResignation(session):
            await self._controller.publishResignationSnapshot(session)

    async def _dispatch_self_play_advance(
        self,
        message: GameWebSocketClientMessage,
    ) -> None:
        if message["type"] != "self_play.advance":
            raise ValueError(
                "_dispatch_self_play_advance requires a self-play advance message."
            )

        session_id = UUID(message["session_id"])
        confirmed_ply = message["confirmed_ply"]
        await self._controller.advance_self_play_turn(
            session_id,
            confirmed_ply,
        )

    async def send_response(
        self,
        websocket: WebSocket,
        response: GameWebSocketServerMessage,
    ) -> None:
        """Send a controller-produced game response as a JSON frame."""
        # 
        await websocket.send_json(response)

    async def sendStartResult(
        self,
        websocket: WebSocket,
        result: GameWebSocketServerMessage,
    ) -> None:
        """Send only a declared startup success or failure response."""
        if result["type"] not in ("started", "start_failed"):
            raise ValueError(
                "A start result must be a started or start_failed message."
            )

        # 
        await self.send_response(websocket, result)
        self._remember_started_session(websocket, result)

    async def send_game_response(
        self,
        response: GameWebSocketServerMessage,
    ) -> None:
        """Send on the connection that dispatched the controller operation."""
        websocket = self._active_connection.get()
        if websocket is None:
            raise RuntimeError(
                "There is no active game WebSocket for this response."
            )
        await self.send_response(websocket, response)
        self._remember_started_session(websocket, response)

    def _remember_started_session(
        self,
        websocket: WebSocket,
        response: GameWebSocketServerMessage,
    ) -> None:
        if response["type"] != "started":
            return
        if self._active_connection.get() is not websocket:
            return

        try:
            session_id = UUID(response["snapshot"]["session_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "A started response must identify its game session."
            ) from exc
        self._active_session_id.set(session_id)

    @staticmethod
    def _decode_client_message(
        message: Mapping[str, object],
    ) -> GameWebSocketClientMessage:
        """Validate exact keys and values before narrowing a client message."""
        if any(not isinstance(key, str) for key in message):
            raise ValueError("Game WebSocket message keys must be strings.")

        message_type = message.get("type")
        if not isinstance(message_type, str):
            raise ValueError("A game WebSocket message requires a string type.")

        keys = frozenset(message)

        if message_type == "start":
            if keys != frozenset({"type", "tier"}):
                raise ValueError("The start message has an invalid shape.")

            tier_value = message["tier"]
            if not isinstance(tier_value, str):
                raise ValueError("The start tier must be a string.")
            try:
                tier = AiDifficultyTier(tier_value)
            except ValueError as exc:
                raise ValueError("The start tier is not supported.") from exc

            return cast(
                GameWebSocketClientMessage,
                {"type": "start", "tier": tier},
            )

        if message_type == "move":
            required = frozenset(
                {"type", "session_id", "from_square", "to_square"}
            )
            allowed = required | {"promotion"}
            if not required.issubset(keys) or not keys.issubset(allowed):
                raise ValueError("The move message has an invalid shape.")

            session_id = message["session_id"]
            from_square = message["from_square"]
            to_square = message["to_square"]
            if not isinstance(session_id, str):
                raise ValueError("The move session_id must be a string.")
            if not isinstance(from_square, str):
                raise ValueError("The move from_square must be a string.")
            if not isinstance(to_square, str):
                raise ValueError("The move to_square must be a string.")

            decoded_move: dict[str, object] = {
                "type": "move",
                "session_id": session_id,
                "from_square": from_square,
                "to_square": to_square,
            }
            if "promotion" in message:
                promotion = message["promotion"]
                if not isinstance(promotion, str):
                    raise ValueError("The move promotion must be a string.")
                if promotion not in {piece.value for piece in PromotionPiece}:
                    raise ValueError("The move promotion is not supported.")
                decoded_move["promotion"] = PromotionPiece(promotion)

            # The discriminator, required fields, optional field, and exact key set
            # have all been validated above.
            return cast(GameWebSocketClientMessage, decoded_move)

        if message_type == "resign":
            if keys != frozenset({"type"}):
                raise ValueError("The resign message has an invalid shape.")
            return cast(
                GameWebSocketClientMessage,
                {"type": "resign"},
            )

        if message_type == "self_play.advance":
            required = frozenset(
                {"type", "session_id", "confirmed_ply"}
            )
            if keys != required:
                raise ValueError(
                    "The self-play advance message has an invalid shape."
                )

            session_id = message["session_id"]
            confirmed_ply = message["confirmed_ply"]
            if not isinstance(session_id, str):
                raise ValueError(
                    "The self-play advance session_id must be a string."
                )
            if type(confirmed_ply) is not int:
                raise ValueError(
                    "The self-play advance confirmed_ply must be an integer."
                )

            return cast(
                GameWebSocketClientMessage,
                {
                    "type": "self_play.advance",
                    "session_id": session_id,
                    "confirmed_ply": confirmed_ply,
                },
            )

        raise ValueError("The game WebSocket message type is not declared.")

    @staticmethod
    def _snapshot_transport_payload(
        snapshot: ConfirmedChessGameSnapshot,
    ) -> GameSnapshotTransportPayload:
        last_move: dict[str, object] | None = None
        if snapshot.last_move is not None:
            last_move = {
                "fromSquare": snapshot.last_move.from_square,
                "toSquare": snapshot.last_move.to_square,
            }
            if snapshot.last_move.promotion is not None:
                last_move["promotion"] = snapshot.last_move.promotion

        status: dict[str, object] = {"kind": snapshot.status.kind.value}
        if snapshot.status.kind is GameSnapshotStatusKind.DISCONNECT_FORFEIT:
            winner_color = snapshot.status.winner_color
            if winner_color is None:
                raise ValueError(
                    "A disconnect-forfeit snapshot requires a winner."
                )
            status["winnerColor"] = winner_color

        return cast(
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


# 
