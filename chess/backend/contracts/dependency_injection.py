from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol
from uuid import UUID

if TYPE_CHECKING:
    from backend.contracts.transport import GameWebSocketServerMessage
    from backend.models import (
        AiDifficultyTier,
        AuthoritativeChessGameSessionAggregate,
        ChessMove,
        ConfirmedChessGameSnapshot,
    )


class IWebSocketEndpointGame(Protocol):
    async def send_game_response(
        self,
        response: GameWebSocketServerMessage,
    ) -> None: ...


class IAuthoritativeGameSessionController(Protocol):
    async def start_session(self, tier: AiDifficultyTier) -> None: ...

    async def process_ai_game_move(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> None: ...

    def get_session(
        self,
        session_id: UUID,
    ) -> Optional[AuthoritativeChessGameSessionAggregate]: ...

    def process_submitted_move(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> Optional[ConfirmedChessGameSnapshot]: ...

    def processResignation(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> bool: ...

    async def publishResignationSnapshot(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> None: ...

    def validateSelfPlayAdvance(
        self, session_id: UUID, observed_confirmed_ply: int
    ) -> bool: ...

    async def advance_self_play_turn(
        self, session_id: UUID, observed_confirmed_ply: int
    ) -> None: ...
