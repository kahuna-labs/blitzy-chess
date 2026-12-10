import { Chess } from "chess.js";

export class ChessJsDisplayMirror {
  /**
   * Rebuilds a display-only position from confirmed FEN.
   * The returned position is for presentation queries, not authoritative game state.
   */
  // 
  rebuildFromFen(fen: string): Chess {
    return new Chess(fen);
  }
}

//
