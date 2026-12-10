import { useEffect, useMemo, useState } from "react";
import type { CSSProperties, ReactElement } from "react";
import type { Square } from "chess.js";
import { Chessboard } from "react-chessboard";

import { ChessJsDisplayMirror } from "../../chess/ChessJsDisplayMirror";
import type { IPromotionDialog } from "../../contracts/interfaces";
import { PromotionDialog } from "./PromotionDialog";
import type {
  ChessColor,
  ChessMove,
  PromotionPiece,
} from "../../types/domain";
import type { ConfirmedGameClientProjection } from "../../types/clientRuntime";
import "../../styles/application.css";

interface TwoDimensionalBoardProps {
  confirmedGame: ConfirmedGameClientProjection;
  orientation: ChessColor;
  onMoveIntent: (move: ChessMove) => void;
  interactionDisabled?: boolean;
}

function isChessboardSquare(value: string): value is Square {
  return /^[a-h][1-8]$/.test(value);
}

function isPromotionPiece(value: unknown): value is PromotionPiece {
  return value === "q" || value === "r" || value === "b" || value === "n";
}

export function TwoDimensionalBoard({
  confirmedGame,
  orientation,
  onMoveIntent,
  interactionDisabled,
}: TwoDimensionalBoardProps): ReactElement {
  const position = useMemo(
    () => new ChessJsDisplayMirror().rebuildFromFen(confirmedGame.fen),
    [confirmedGame.fen],
  );
  const [selectedSquare, setSelectedSquare] = useState<Square | null>(null);
  const [stagedDestination, setStagedDestination] = useState<Square | null>(
    null,
  );
  const [pendingPromotion, setPendingPromotion] = useState<ChessMove | null>(
    null,
  );
  const previousSnapshot = useMemo(
    () => ({
      sessionId: confirmedGame.sessionId,
      ply: confirmedGame.ply,
      fen: confirmedGame.fen,
      statusKind: confirmedGame.status.kind,
    }),
    [
      confirmedGame.fen,
      confirmedGame.ply,
      confirmedGame.sessionId,
      confirmedGame.status.kind,
    ],
  );
  const [observedSnapshot, setObservedSnapshot] = useState(previousSnapshot);

  useEffect(() => {
    if (
      observedSnapshot.sessionId === previousSnapshot.sessionId &&
      observedSnapshot.ply === previousSnapshot.ply &&
      observedSnapshot.fen === previousSnapshot.fen &&
      observedSnapshot.statusKind === previousSnapshot.statusKind
    ) {
      return;
    }

    setObservedSnapshot(previousSnapshot);

    if (selectedSquare !== null) {
      setSelectedSquare(null);
    }
    if (stagedDestination !== null) {
      setStagedDestination(null);
    }
    if (pendingPromotion !== null) {
      setPendingPromotion(null);
    }
  }, [
    observedSnapshot,
    pendingPromotion,
    previousSnapshot,
    selectedSquare,
    stagedDestination,
  ]);

  const canInteract =
    confirmedGame.status.kind === "active" && interactionDisabled !== true;

  const selectedMoves = useMemo(() => {
    if (!canInteract || selectedSquare === null) {
      return [];
    }

    return position.moves({ square: selectedSquare, verbose: true });
  }, [canInteract, position, selectedSquare]);

  const legalDestinations = useMemo(
    () => new Set(selectedMoves.map((move) => move.to)),
    [selectedMoves],
  );

  const checkedKingSquare = useMemo(
    () => {
      if (!position.isCheck()) {
        return null;
      }

      const checkedColor = position.turn();
      return (
        position
          .board()
          .flat()
          .find((piece) => piece?.type === "k" && piece.color === checkedColor)
          ?.square ?? null
      );
    },
    [position],
  );

  const squareStyles = useMemo<Record<string, CSSProperties>>(() => {
    const styles: Record<string, CSSProperties> = {};

    const mergeStyle = (square: string, style: CSSProperties): void => {
      styles[square] = Object.assign({}, styles[square], style);
    };

    if (confirmedGame.lastMove !== null) {
      mergeStyle(confirmedGame.lastMove.fromSquare, {
        backgroundColor: "var(--board-last-move)",
      });
      mergeStyle(confirmedGame.lastMove.toSquare, {
        backgroundColor: "var(--board-last-move)",
      });
    }

    legalDestinations.forEach((square) => {
      mergeStyle(square, {
        backgroundImage:
          position.get(square) === undefined
            ? "radial-gradient(circle, var(--board-legal-target) 22%, transparent 24%)"
            : "radial-gradient(circle, transparent 56%, var(--board-legal-target) 58%)",
      });
    });

    if (selectedSquare !== null) {
      mergeStyle(selectedSquare, {
        backgroundColor: "var(--board-selected-square)",
      });
    }

    if (stagedDestination !== null) {
      mergeStyle(stagedDestination, {
        boxShadow: "var(--board-selected-ring)",
      });
    }

    if (checkedKingSquare !== null) {
      mergeStyle(checkedKingSquare, {
        backgroundImage:
          "radial-gradient(circle, var(--board-checked-king), rgb(179 52 44 / 24%))",
      });
    }

    return styles;
  }, [
    checkedKingSquare,
    confirmedGame.lastMove,
    legalDestinations,
    position,
    selectedSquare,
    stagedDestination,
  ]);

  function clearStagedInteraction(): void {
    if (selectedSquare !== null) {
      setSelectedSquare(null);
    }
    if (stagedDestination !== null) {
      setStagedDestination(null);
    }
    if (pendingPromotion !== null) {
      setPendingPromotion(null);
    }
  }

  function submitMoveIntent(move: ChessMove): void {
    try {
      onMoveIntent(move);
    } finally {
      clearStagedInteraction();
    }
  }

  function handleCompletedMove(source: string, target: string): void {
    // Stage a board intent and delegate it; the supplied FEN remains the displayed position.
    if (!canInteract || !isChessboardSquare(source) || !isChessboardSquare(target)) {
      return;
    }

    const candidates = position
      .moves({ square: source, verbose: true })
      .filter((move) => move.to === target);

    if (candidates.length === 0) {
      return;
    }

    setSelectedSquare(source);
    setStagedDestination(target);

    if (candidates.some((move) => move.promotion !== undefined)) {
      setPendingPromotion({
        fromSquare: source,
        toSquare: target,
      });
      return;
    }

    submitMoveIntent({
      fromSquare: source,
      toSquare: target,
    });
  }

  function clickToMove(square: string): void {
    // Use the confirmed-position mirror for display guidance only; never apply a candidate move to it.
    if (!canInteract || !isChessboardSquare(square) || pendingPromotion !== null) {
      return;
    }

    if (selectedSquare === square) {
      clearStagedInteraction();
      return;
    }

    if (selectedSquare !== null && legalDestinations.has(square)) {
      handleCompletedMove(selectedSquare, square);
      return;
    }

    const piece = position.get(square);
    const sideToMove = confirmedGame.sideToMove === "white" ? "w" : "b";

    if (
      piece === undefined ||
      piece.color !== sideToMove ||
      position.moves({ square, verbose: true }).length === 0
    ) {
      clearStagedInteraction();
      return;
    }

    setSelectedSquare(square);
    setStagedDestination(null);
  }

  function completePromotion(move: ChessMove, piece: PromotionPiece): void {
    // Return exactly one permitted promotion choice with the staged move.
    if (pendingPromotion === null) {
      throw new TypeError("A promotion choice requires a staged promotion move.");
    }

    submitMoveIntent({
      fromSquare: move.fromSquare,
      toSquare: move.toSquare,
      promotion: piece,
    });
  }

  const choosePromotion: IPromotionDialog["choosePromotion"] = (...args) => {
    const [candidate] = args;

    if (!isPromotionPiece(candidate)) {
      throw new TypeError("The promotion dialog returned an invalid piece code.");
    }
    if (pendingPromotion === null) {
      throw new TypeError("A promotion choice requires a staged promotion move.");
    }

    completePromotion(pendingPromotion, candidate);
  };

  // The board and its display queries derive from the same confirmed FEN and projection.
  return (
    <div
      aria-disabled={!canInteract}
      aria-label="Chess board"
      className="board-2d"
    >
      <Chessboard
        position={confirmedGame.fen}
        boardOrientation={orientation}
        arePiecesDraggable={canInteract && pendingPromotion === null}
        customDarkSquareStyle={{ backgroundColor: "var(--board-dark-square)" }}
        customLightSquareStyle={{ backgroundColor: "var(--board-light-square)" }}
        customSquareStyles={squareStyles}
        onSquareClick={clickToMove}
        onPieceDrop={(sourceSquare, targetSquare) => {
          handleCompletedMove(sourceSquare, targetSquare);
          return false;
        }}
      />
      {pendingPromotion !== null && (
        <PromotionDialog
          stagedMove={pendingPromotion}
          choosePromotion={choosePromotion}
        />
      )}
    </div>
  );
}

// 
