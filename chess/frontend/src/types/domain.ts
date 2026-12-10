export type GameSnapshotStatusKind =
  | "active"
  | "checkmate"
  | "stalemate"
  | "draw"
  | "resignation"
  | "disconnect_forfeit";

export interface ScoredMoveAlternative {
  move: ChessMove;
  scoreCp: number;
}

export interface AiMoveAnalysis {
  why: string;
  evaluation: EvaluationComponentsCp;
  alternatives: readonly ScoredMoveAlternative[];
}

export interface ChessMove {
  fromSquare: string;
  toSquare: string;
  promotion?: PromotionPiece;
}

export type RoomParticipantToken = string;

export type SixCharacterRoomCode = string;

export interface EvaluationComponentsCp {
  materialCp: number;
  pieceSquareCp: number;
  pawnStructureCp: number;
  kingSafetyCp: number;
  mobilityCp: number;
  totalCp: number;
}

export type GameSnapshotStatus =
  | { kind: "active" }
  | { kind: "checkmate" }
  | { kind: "stalemate" }
  | { kind: "draw" }
  | { kind: "resignation" }
  | { kind: "disconnect_forfeit"; winnerColor: ChessColor };

export type PromotionPiece = "q" | "r" | "b" | "n";

export type AiDifficultyTier = "easy" | "medium" | "hard";

export type ChessColor = "white" | "black";

export interface ConfirmedAiMoveAnalysis {
  sessionId: string;
  ply: number;
  analysis: AiMoveAnalysis;
}
