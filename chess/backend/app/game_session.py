from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from time import monotonic
from typing import cast
from uuid import UUID, uuid4

import chess

from backend.app.config import SharedRuntimeConfig
from backend.contracts.dependency_injection import IWebSocketEndpointGame
from backend.contracts.failures import FailureHandlingContract, RuntimeFailure
from backend.contracts.session_lifecycle import (
    AuthoritativeChessSessionLifecycleStateMachine,
)
from backend.contracts.transport import (
    GameSnapshotTransportPayload,
    GameWebSocketServerMessage,
)
from backend.engine.runtime_dependencies import (
    AISearchRuntimeDependenciesDataAccessManager,
)
from backend.models import (
    AiDifficultyTier,
    AiMoveAnalysis,
    AiSearchCandidateResult,
    AuthoritativeChessGameSessionAggregate,
    ChessColor,
    ChessMove,
    ChessSessionStatus,
    ConfirmedAiMoveAnalysis,
    ConfirmedChessGameSnapshot,
    EvaluationComponentsCp,
    GameSnapshotStatus,
    GameSnapshotStatusKind,
    PromotionPiece,
    ScoredMoveAlternative,
)


__all__ = ["AuthoritativeGameSessionController"]


_PROMOTION_TO_CHESS: dict[PromotionPiece, chess.PieceType] = {
    PromotionPiece.QUEEN: chess.QUEEN,
    PromotionPiece.ROOK: chess.ROOK,
    PromotionPiece.BISHOP: chess.BISHOP,
    PromotionPiece.KNIGHT: chess.KNIGHT,
}

_PROMOTION_FROM_CHESS: dict[chess.PieceType, PromotionPiece] = {
    chess.QUEEN: PromotionPiece.QUEEN,
    chess.ROOK: PromotionPiece.ROOK,
    chess.BISHOP: PromotionPiece.BISHOP,
    chess.KNIGHT: PromotionPiece.KNIGHT,
}

_SNAPSHOT_KIND_BY_SESSION_STATUS: dict[
    ChessSessionStatus,
    GameSnapshotStatusKind,
] = {
    ChessSessionStatus.ACTIVE: GameSnapshotStatusKind.ACTIVE,
    ChessSessionStatus.CHECKMATE: GameSnapshotStatusKind.CHECKMATE,
    ChessSessionStatus.STALEMATE: GameSnapshotStatusKind.STALEMATE,
    ChessSessionStatus.DRAW: GameSnapshotStatusKind.DRAW,
    ChessSessionStatus.RESIGNATION: GameSnapshotStatusKind.RESIGNATION,
}


class AuthoritativeGameSessionController:
    """Owns authoritative in-process chess sessions and their mutations."""

    def __init__(
        self,
        shared_runtime_config: SharedRuntimeConfig,
        game_endpoint: IWebSocketEndpointGame,
        failure_handling: FailureHandlingContract,
        runtime_dependencies: AISearchRuntimeDependenciesDataAccessManager,
    ) -> None:
        self._shared_runtime_config = shared_runtime_config
        self._game_endpoint = game_endpoint
        self._failure_handling = failure_handling
        self._runtime_dependencies = runtime_dependencies
        self._ai_search_engine = runtime_dependencies.ai_search_engine
        self._sessions: dict[UUID, AuthoritativeChessGameSessionAggregate] = {}
        self._ai_turn_started_at: dict[tuple[UUID, int], float] = {}
        self._self_play_advance_locks: dict[UUID, asyncio.Lock] = {}

    def create_session(
        self,
        tier: AiDifficultyTier,
    ) -> AuthoritativeChessGameSessionAggregate | None:
        """Create an in-process session only after its tier settings validate."""
        try:
            configuration = self._shared_runtime_config.load_and_validate()
            search_limits = configuration.ai_tiers[tier]
        except (OSError, ValueError, KeyError):
            return None

        board = chess.Board()
        session = AuthoritativeChessGameSessionAggregate(
            session_id=uuid4(),
            board=board,
            fen=board.fen(),
            ply=board.ply(),
            side_to_move=ChessColor.WHITE,
            san_history=[],
            last_move=None,
            tier=tier,
            search_limits=search_limits,
            status=ChessSessionStatus.ACTIVE,
        )
        self._sessions[session.session_id] = session
        self._self_play_advance_locks[session.session_id] = asyncio.Lock()
        return session

    def create_multiplayer_session(
        self,
    ) -> AuthoritativeChessGameSessionAggregate:
        """Create and register a human-versus-human session without AI limits."""
        board = chess.Board()
        session = AuthoritativeChessGameSessionAggregate(
            session_id=uuid4(),
            board=board,
            fen=board.fen(),
            ply=board.ply(),
            side_to_move=ChessColor.WHITE,
            san_history=[],
            last_move=None,
            tier=None,
            search_limits=None,
            status=ChessSessionStatus.ACTIVE,
        )
        self._sessions[session.session_id] = session
        self._self_play_advance_locks[session.session_id] = asyncio.Lock()
        return session

    def get_session(
        self,
        session_id: UUID,
    ) -> AuthoritativeChessGameSessionAggregate | None:
        """Return a controller-owned session by its authoritative identifier."""
        return self._sessions.get(session_id)

    async def start_session(self, tier: AiDifficultyTier) -> None:
        """Create a session and publish its initial result."""
        session = self.create_session(tier)
        if session is None:
            await self.publish_start_result(None, "startup_failed")
            return

        await self.publish_start_result(session, None)

    async def process_ai_game_move(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> None:
        """Commit a human move and complete the resulting AI turn, if any."""
        self._require_current_session(session)

        if (
            session.tier is None
            or session.status is not ChessSessionStatus.ACTIVE
            or session.side_to_move is not ChessColor.WHITE
        ):
            await self._send_game_response(
                cast(
                    GameWebSocketServerMessage,
                    {"type": "move_rejected"},
                )
            )
            return

        snapshot = self._submit_move(session, move)
        if snapshot is None:
            await self._send_game_response(
                cast(
                    GameWebSocketServerMessage,
                    {"type": "move_rejected"},
                )
            )
            return

        await self._send_snapshot(session)
        if session.status is ChessSessionStatus.ACTIVE:
            await self.completeAiTurn(session)

    async def publish_start_result(
        self,
        session: AuthoritativeChessGameSessionAggregate | None,
        failure_code: str | None,
    ) -> None:
        """Publish either a successful initial snapshot or a start failure."""
        # 
        if session is None:
            if failure_code is None:
                raise ValueError("A failed start requires a failure code.")
            response = cast(
                GameWebSocketServerMessage,
                {"type": "start_failed", "code": failure_code},
            )
        else:
            if failure_code is not None:
                raise ValueError("A successful start cannot include a failure code.")
            self._require_current_session(session)
            response = cast(
                GameWebSocketServerMessage,
                {
                    "type": "started",
                    "snapshot": self._snapshot_transport_payload(
                        self._confirmed_snapshot(session)
                    ),
                },
            )

        await self._send_game_response(response)

    def submitMove(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> ConfirmedChessGameSnapshot | None:
        """Validate and commit a domain move against the authoritative board."""
        # 
        return self._submit_move(session, move)

    def process_submitted_move(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> ConfirmedChessGameSnapshot | None:
        """Process an already-decoded move using the same authoritative path."""
        # 
        return self._submit_move(session, move)

    def validateCommitAndPublishMove(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> ConfirmedChessGameSnapshot | None:
        """Commit a legal move and return its confirmed projection."""
        # 
        return self._submit_move(session, move)

    def _submit_move(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: ChessMove,
    ) -> ConfirmedChessGameSnapshot | None:
        self._require_current_session(session)
        if session.status is not ChessSessionStatus.ACTIVE:
            return None

        try:
            chess_move = self._to_chess_move(move)
        except ValueError:
            return None
        if not session.board.is_legal(chess_move):
            return None

        return self._commit_legal_move(session, chess_move)

    def _commit_legal_move(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        move: chess.Move,
    ) -> ConfirmedChessGameSnapshot:
        san = session.board.san(move)
        session.board.push(move)
        session.san_history.append(san)
        session.fen = session.board.fen()
        session.ply = session.board.ply()
        session.side_to_move = self._side_to_move(session.board)
        session.last_move = self._to_domain_move(move)

        next_status = self._status_after_move(session.board)
        if next_status is not ChessSessionStatus.ACTIVE:
            session.status = AuthoritativeChessSessionLifecycleStateMachine.transition(
                session.status,
                next_status,
            )

        return self._confirmed_snapshot(session)

    async def runAiTurn(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        tier: AiDifficultyTier,
    ) -> AiSearchCandidateResult:
        """Run synchronous search off the event loop and return its candidate."""
        # 
        self._require_current_session(session)
        if session.status is not ChessSessionStatus.ACTIVE:
            raise ValueError("An AI turn requires an active session.")
        if session.tier is None or tier is not session.tier:
            raise ValueError("The AI tier must match the session tier.")
        configuration = self._shared_runtime_config.load_and_validate()
        limits = configuration.ai_tiers[tier]
        observed_ply = session.ply
        position_copy = session.board.copy(stack=True)
        turn_started_at = monotonic()

        initialized_resources = (
            self._runtime_dependencies.get_initialized_resources()
        )
        result = await asyncio.to_thread(
            self._ai_search_engine.search,
            position_copy,
            limits,
            initialized_resources,
        )
        if not self.validateSelfPlayAdvance(session.session_id, observed_ply):
            raise RuntimeError("The session changed while its AI move was searched.")
        self._ai_turn_started_at[(session.session_id, observed_ply)] = turn_started_at
        return result

    def handleSearchResult(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        result: AiSearchCandidateResult,
    ) -> ConfirmedChessGameSnapshot | None:
        """Treat a search result as a candidate until it passes board legality."""
        # 
        self._require_current_session(session)
        if session.status is not ChessSessionStatus.ACTIVE:
            return None

        move = self._to_chess_move(result.move)
        if not session.board.is_legal(move):
            self._failure_handling.propagate(
                RuntimeFailure(
                    failure_class="worker",
                    operation="validate_ai_candidate",
                    message=(
                        "AIChessSearchEngine returned a move that is not legal "
                        "on the authoritative position."
                    ),
                )
            )
            self._ai_turn_started_at.pop((session.session_id, session.ply), None)
            return None

        return self._commit_legal_move(session, move)

    async def publishAiResult(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        result: AiSearchCandidateResult,
    ) -> None:
        """Publish a previously committed AI move, then its matching analysis."""
        # 
        self._require_committed_result(session, result)
        turn_started_at = self._ai_turn_started_at.pop(
            (session.session_id, session.ply - 1)
        )
        await self.checkAiPublicationGate(
            turn_started_at,
            self._candidate_ready(),
        )
        await self._send_snapshot(session)
        await self.publishAnalysis(session, result.analysis)

    async def completeAiTurn(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> None:
        """Search, validate, commit, and publish one ordinary AI turn."""
        self._require_current_session(session)
        if (
            session.status is not ChessSessionStatus.ACTIVE
            or session.tier is None
            or session.side_to_move is not ChessColor.BLACK
        ):
            return

        result = await self.runAiTurn(session, session.tier)
        snapshot = self.handleSearchResult(session, result)
        if snapshot is None:
            return
        await self.publishAiResult(session, result)

    async def checkAiPublicationGate(
        self,
        turn_started_at: float,
        candidate_ready: Awaitable[None],
    ) -> None:
        """Wait for candidate readiness and the configured minimum AI delay."""
        # 
        await candidate_ready
        configuration = self._shared_runtime_config.load_and_validate()
        minimum_delay_seconds = (
            configuration.min_ai_delay_ms / 1000.0
        )
        remaining_seconds = minimum_delay_seconds - (
            monotonic() - turn_started_at
        )
        if remaining_seconds > 0:
            await asyncio.sleep(remaining_seconds)

    async def searchSelfPlayTurn(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> AiSearchCandidateResult | None:
        """Search and commit one self-play candidate through the shared path."""
        # 
        observed_ply = session.ply
        tier = session.tier
        if tier is None:
            raise ValueError("A self-play session requires an AI difficulty tier.")
        result = await self.runAiTurn(session, tier)
        if not self.validateSelfPlayAdvance(session.session_id, observed_ply):
            self._ai_turn_started_at.pop(
                (session.session_id, observed_ply), None
            )
            return None
        snapshot = self.handleSearchResult(session, result)
        if snapshot is None:
            return None
        if session.ply != observed_ply + 1:
            raise RuntimeError("The self-play search did not commit one ply.")
        return result

    async def advance_self_play_turn(
        self,
        session_id: UUID,
        observed_confirmed_ply: int,
    ) -> None:
        """Advance one validated self-play ply and publish its result."""
        lock = self._self_play_advance_locks.get(session_id)
        if lock is None:
            return

        async with lock:
            if not self.validateSelfPlayAdvance(
                session_id,
                observed_confirmed_ply,
            ):
                return
            session = self._sessions[session_id]
            result = await self.searchSelfPlayTurn(session)
            if result is None:
                return
            await self.completeSelfPlayAiTurn(session, result)

    async def completeSelfPlayAiTurn(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        result: AiSearchCandidateResult,
    ) -> None:
        """Publish the confirmed self-play snapshot before its analysis."""
        # 
        self._require_committed_result(session, result)
        turn_started_at = self._ai_turn_started_at.pop(
            (session.session_id, session.ply - 1)
        )
        await self.checkAiPublicationGate(
            turn_started_at,
            self._candidate_ready(),
        )
        await self._send_snapshot(session)
        await self.publishAnalysis(session, result.analysis)

    async def publishAnalysis(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        analysis: AiMoveAnalysis,
    ) -> None:
        """Publish analysis associated with the session's committed ply."""
        self._require_current_session(session)
        confirmed_analysis = ConfirmedAiMoveAnalysis(
            session_id=session.session_id,
            ply=session.ply,
            analysis=analysis,
        )
        response = cast(
            GameWebSocketServerMessage,
            {
                "type": "analysis",
                "sessionId": str(confirmed_analysis.session_id),
                "ply": confirmed_analysis.ply,
                "analysis": self._analysis_transport_payload(
                    confirmed_analysis.analysis
                ),
            },
        )
        await self._send_game_response(response)

    def validateSelfPlayAdvance(
        self,
        session_id: UUID,
        observed_confirmed_ply: int,
    ) -> bool:
        """Permit advancement only for the current active confirmed ply."""
        # 
        session = self._sessions.get(session_id)
        return (
            session is not None
            and session.status is ChessSessionStatus.ACTIVE
            and session.ply == observed_confirmed_ply
        )

    def processResignation(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> bool:
        """Record resignation without changing the chess position or history."""
        # 
        self._require_current_session(session)
        if session.status is not ChessSessionStatus.ACTIVE:
            return False

        session.status = AuthoritativeChessSessionLifecycleStateMachine.transition(
            session.status,
            ChessSessionStatus.RESIGNATION,
        )
        return True

    async def publishResignationSnapshot(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> None:
        """Publish the confirmed terminal resignation snapshot."""
        # 
        self._require_current_session(session)
        if session.status is not ChessSessionStatus.RESIGNATION:
            raise ValueError("A resignation snapshot requires a resigned session.")
        await self._send_snapshot(session)

    async def _send_snapshot(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> None:
        response = cast(
            GameWebSocketServerMessage,
            {
                "type": "snapshot",
                "snapshot": self._snapshot_transport_payload(
                    self._confirmed_snapshot(session)
                ),
            },
        )
        await self._send_game_response(response)

    async def _send_game_response(
        self,
        response: GameWebSocketServerMessage,
    ) -> None:
        await self._game_endpoint.send_game_response(response)

    async def _candidate_ready(self) -> None:
        return None

    def _require_current_session(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> None:
        if self._sessions[session.session_id] is not session:
            raise ValueError("The session is not owned by this controller.")

    def _require_committed_result(
        self,
        session: AuthoritativeChessGameSessionAggregate,
        result: AiSearchCandidateResult,
    ) -> None:
        self._require_current_session(session)
        if session.ply == 0 or session.last_move != result.move:
            raise ValueError(
                "The AI result must match the session's committed last move."
            )

    @staticmethod
    def _to_chess_move(move: ChessMove) -> chess.Move:
        promotion = (
            _PROMOTION_TO_CHESS[move.promotion]
            if move.promotion is not None
            else None
        )
        return chess.Move(
            from_square=chess.parse_square(move.from_square),
            to_square=chess.parse_square(move.to_square),
            promotion=promotion,
        )

    @staticmethod
    def _to_domain_move(move: chess.Move) -> ChessMove:
        promotion = (
            _PROMOTION_FROM_CHESS[move.promotion]
            if move.promotion is not None
            else None
        )
        return ChessMove(
            from_square=chess.square_name(move.from_square),
            to_square=chess.square_name(move.to_square),
            promotion=promotion,
        )

    @staticmethod
    def _side_to_move(board: chess.Board) -> ChessColor:
        return ChessColor.WHITE if board.turn == chess.WHITE else ChessColor.BLACK

    @staticmethod
    def _status_after_move(board: chess.Board) -> ChessSessionStatus:
        if board.is_checkmate():
            return ChessSessionStatus.CHECKMATE
        if board.is_stalemate():
            return ChessSessionStatus.STALEMATE
        if board.outcome(claim_draw=True) is not None:
            return ChessSessionStatus.DRAW
        return ChessSessionStatus.ACTIVE

    def _confirmed_snapshot(
        self,
        session: AuthoritativeChessGameSessionAggregate,
    ) -> ConfirmedChessGameSnapshot:
        return ConfirmedChessGameSnapshot(
            session_id=session.session_id,
            ply=session.ply,
            fen=session.fen,
            san_history=tuple(session.san_history),
            last_move=session.last_move,
            side_to_move=session.side_to_move,
            status=GameSnapshotStatus(
                kind=_SNAPSHOT_KIND_BY_SESSION_STATUS[session.status]
            ),
        )

    def _snapshot_transport_payload(
        self,
        snapshot: ConfirmedChessGameSnapshot,
    ) -> GameSnapshotTransportPayload:
        last_move: dict[str, object] | None
        if snapshot.last_move is None:
            last_move = None
        else:
            last_move = self._move_transport_payload(snapshot.last_move)

        status: dict[str, object] = {
            "kind": snapshot.status.kind.value,
        }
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

    @staticmethod
    def _move_transport_payload(move: ChessMove) -> dict[str, object]:
        payload: dict[str, object] = {
            "fromSquare": move.from_square,
            "toSquare": move.to_square,
        }
        if move.promotion is not None:
            payload["promotion"] = move.promotion
        return payload

    def _analysis_transport_payload(
        self,
        analysis: AiMoveAnalysis,
    ) -> dict[str, object]:
        evaluation: EvaluationComponentsCp = analysis.evaluation
        alternatives: tuple[ScoredMoveAlternative, ...] = analysis.alternatives
        return {
            "why": analysis.why,
            "evaluation": {
                "materialCp": evaluation.material_cp,
                "pieceSquareCp": evaluation.piece_square_cp,
                "pawnStructureCp": evaluation.pawn_structure_cp,
                "kingSafetyCp": evaluation.king_safety_cp,
                "mobilityCp": evaluation.mobility_cp,
                "totalCp": evaluation.total_cp,
            },
            "alternatives": tuple(
                {
                    "move": self._move_transport_payload(alternative.move),
                    "scoreCp": alternative.score_cp,
                }
                for alternative in alternatives
            ),
        }


# 
# ABReqId3 is promotion-dialog behavior; ABReqId56 is browser socket startup; ABReqId102 is development-process startup.
