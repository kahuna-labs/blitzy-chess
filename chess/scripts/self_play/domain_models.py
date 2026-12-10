from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class GameSnapshotStatusKind(str, Enum):
    ACTIVE = "active"
    CHECKMATE = "checkmate"
    STALEMATE = "stalemate"
    DRAW = "draw"
    RESIGNATION = "resignation"
    DISCONNECT_FORFEIT = "disconnect_forfeit"


class PromotionPiece(str, Enum):
    QUEEN = "q"
    ROOK = "r"
    BISHOP = "b"
    KNIGHT = "n"


class AiDifficultyTier(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ChessColor(str, Enum):
    WHITE = "white"
    BLACK = "black"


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
class ConfirmedAiMoveAnalysis:
    session_id: UUID
    ply: int
    analysis: AiMoveAnalysis
