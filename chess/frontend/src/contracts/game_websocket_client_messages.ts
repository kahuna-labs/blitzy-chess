import type { AiDifficultyTier, PromotionPiece } from "../types/domain";

export type GameWebSocketClientMessage =
  | {
      type: "start";
      tier: AiDifficultyTier;
    }
  | {
      type: "move";
      session_id: string;
      from_square: string;
      to_square: string;
      promotion?: PromotionPiece;
    }
  | {
      type: "resign";
    }
  | {
      type: "self_play.advance";
      session_id: string;
      confirmed_ply: number;
    };
