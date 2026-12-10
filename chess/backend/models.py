from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from uuid import UUID

import chess


class AiDifficultyTier(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ChessColor(str, Enum):
    WHITE = "white"
    BLACK = "black"


class PromotionPiece(str, Enum):
    QUEEN = "q"
    ROOK = "r"
    BISHOP = "b"
    KNIGHT = "n"


class ChessSessionStatus(str, Enum):
    ACTIVE = "active"
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    DRAW = "draw"
    RESIGNATION = "resignation"


class GameSnapshotStatusKind(str, Enum):
    ACTIVE = "active"
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    DRAW = "draw"
    RESIGNATION = "resignation"
    DISCONNECT_FORFEIT = "disconnect_forfeit"


class ParticipantConnectionState(str, Enum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"


class RoomMemberOperation(str, Enum):
    SUBMIT_ROOM_MOVE = "submit_room_move"
    READ_ROOM_STATE = "read_room_state"


class RoomMemberOperationDecision(str, Enum):
    PERMIT = "permit"
    DENY = "deny"


class RoomCodeAdmissionDecision(str, Enum):
    PERMIT = "permit"
    DENY = "deny"


class BackendReadinessState(str, Enum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class AiSearchLimits:
    depth: int
    time_budget_seconds: float


@dataclass(frozen=True, slots=True)
class ChessMove:
    from_square: str
    to_square: str
    promotion: PromotionPiece | None = None

    @property
    def uci(self) -> str:
        promotion = self.promotion.value if self.promotion is not None else ""
        return f"{self.from_square}{self.to_square}{promotion}"


@dataclass(frozen=True, slots=True)
class EvaluationComponentsCp:
    material_cp: int
    piece_square_cp: int
    pawn_structure_cp: int
    king_safety_cp: int
    mobility_cp: int
    total_cp: int


@dataclass(frozen=True, slots=True)
class ScoredMoveAlternative:
    move: ChessMove
    score_cp: int


@dataclass(frozen=True, slots=True)
class AiMoveAnalysis:
    why: str
    evaluation: EvaluationComponentsCp
    alternatives: tuple[ScoredMoveAlternative, ...]

    def __post_init__(self) -> None:
        if len(self.alternatives) > 3:
            raise ValueError("At most three alternatives are allowed.")
        expected = tuple(
            sorted(
                self.alternatives,
                key=lambda alternative: (
                    -alternative.score_cp,
                    alternative.move.uci,
                ),
            )
        )
        if self.alternatives != expected:
            raise ValueError("Alternatives must be score- and UCI-ordered.")


@dataclass(frozen=True, slots=True)
class AiSearchCandidateResult:
    move: ChessMove
    analysis: AiMoveAnalysis


@dataclass(frozen=True, slots=True)
class ConfirmedAiMoveAnalysis:
    session_id: UUID
    ply: int
    analysis: AiMoveAnalysis


@dataclass(frozen=True, slots=True)
class GameSnapshotStatus:
    kind: GameSnapshotStatusKind
    winner_color: ChessColor | None = None

    def __post_init__(self) -> None:
        if (
            self.kind is GameSnapshotStatusKind.DISCONNECT_FORFEIT
            and self.winner_color is None
        ):
            raise ValueError("A disconnect-forfeit snapshot requires a winner.")


@dataclass(frozen=True, slots=True)
class SixCharacterRoomCode:
    value: str

    def __post_init__(self) -> None:
        if len(self.value) != 6:
            raise ValueError("A room code must contain exactly six characters.")


@dataclass(frozen=True, slots=True)
class RoomParticipantToken:
    value: str


@dataclass(frozen=True, slots=True)
class ParticipantDisconnectPeriod:
    period_id: UUID
    started_at: datetime
    deadline_at: datetime


@dataclass(frozen=True, slots=True)
class DisconnectForfeitOutcome:
    winner_color: ChessColor


@dataclass
class RoomParticipantBinding:
    participant_token: RoomParticipantToken
    color: ChessColor
    connection_state: ParticipantConnectionState
    disconnect_period: ParticipantDisconnectPeriod | None

    def __post_init__(self) -> None:
        disconnected = (
            self.connection_state is ParticipantConnectionState.DISCONNECTED
        )
        if disconnected != (self.disconnect_period is not None):
            raise ValueError(
                "A disconnect period must exist exactly while disconnected."
            )


@dataclass
class AuthoritativeChessGameSessionAggregate:
    session_id: UUID
    board: chess.Board
    fen: str
    ply: int
    side_to_move: ChessColor
    san_history: list[str]
    last_move: ChessMove | None
    tier: AiDifficultyTier | None
    search_limits: AiSearchLimits | None
    status: ChessSessionStatus


@dataclass
class AuthoritativeMultiplayerRoomAggregate:
    room_id: UUID
    room_code: SixCharacterRoomCode
    game_session_id: UUID
    participants: dict[RoomParticipantToken, RoomParticipantBinding]
    disconnect_forfeit: DisconnectForfeitOutcome | None


@dataclass(frozen=True, slots=True)
class ConfirmedChessGameSnapshot:
    session_id: UUID
    ply: int
    fen: str
    san_history: tuple[str, ...]
    last_move: ChessMove | None
    side_to_move: ChessColor
    status: GameSnapshotStatus
