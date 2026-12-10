import { useEffect, useMemo, useState } from "react";
import type { CSSProperties, ReactElement } from "react";
import { Chess, type Square } from "chess.js";
import { Chessboard } from "react-chessboard";
import { PromotionDialog } from "./PromotionDialogReactive";
import type { ChessColor, ChessMove, PromotionPiece } from "../../types/domain";
import type { ConfirmedGameClientProjection } from "../../types/clientRuntime";

function isChessboardSquare(value: string): value is Square {
  return /^[a-h][1-8]$/.test(value);
}

export function TwoDimensionalBoard({
  confirmedGame,
  orientation,
  onMoveIntent,
}: {
  confirmedGame: ConfirmedGameClientProjection;
  orientation: ChessColor;
  onMoveIntent: (move: ChessMove) => void;
}): ReactElement {
  const position = useMemo(() => new Chess(confirmedGame.fen), [confirmedGame.fen]);
  const [selectedSquare, setSelectedSquare] = useState<string | null>(null);
  const [stagedDestination, setStagedDestination] = useState<string | null>(null);
  const [pendingPromotion, setPendingPromotion] = useState<readonly [string, string] | null>(null);

  const isActive = confirmedGame.status.kind === "active";

  useEffect(() => {
    setSelectedSquare(null);
    setStagedDestination(null);
    setPendingPromotion(null);
  }, [confirmedGame.sessionId, confirmedGame.ply, confirmedGame.fen]);

  const selectedMoves = useMemo(() => {
    if (!isActive || selectedSquare === null) {
      return [];
    }

    return position.moves({
      square: selectedSquare as Square,
      verbose: true,
    });
  }, [isActive, position, selectedSquare]);

  const legalDestinations = useMemo(
    () => new Set(selectedMoves.map((move) => move.to)),
    [selectedMoves],
  );

  const checkedKingSquare = useMemo(() => {
    if (!position.isCheck()) {
      return null;
    }

    const checkedColor = position.turn();
    let kingSquare: string | null = null;

    position.board().forEach((rank, rankIndex) => {
      rank.forEach((piece, fileIndex) => {
        if (piece?.type === "k" && piece.color === checkedColor) {
          kingSquare = `${String.fromCharCode(97 + fileIndex)}${8 - rankIndex}`;
        }
      });
    });

    return kingSquare;
  }, [position]);

  const squareStyles = useMemo<Record<string, CSSProperties>>(() => {
    const styles: Record<string, CSSProperties> = {};

    const mergeStyle = (square: string, style: CSSProperties): void => {
      styles[square] = Object.assign({}, styles[square], style);
    };

    const lastMove = confirmedGame.lastMove;
    if (lastMove !== null) {
      mergeStyle(lastMove.fromSquare, {
        backgroundColor: "rgba(155, 199, 0, 0.38)",
      });
      mergeStyle(lastMove.toSquare, {
        backgroundColor: "rgba(155, 199, 0, 0.38)",
      });
    }

    legalDestinations.forEach((square) => {
      mergeStyle(square, {
        backgroundImage:
          "radial-gradient(circle, rgba(25, 25, 25, 0.3) 22%, transparent 24%)",
      });
    });

    if (selectedSquare !== null) {
      mergeStyle(selectedSquare, {
        backgroundColor: "rgba(246, 246, 105, 0.72)",
      });
    }

    if (stagedDestination !== null) {
      mergeStyle(stagedDestination, {
        boxShadow: "inset 0 0 0 4px rgba(246, 246, 105, 0.9)",
      });
    }

    if (checkedKingSquare !== null) {
      mergeStyle(checkedKingSquare, {
        backgroundImage:
          "radial-gradient(circle, rgba(220, 38, 38, 0.78), rgba(220, 38, 38, 0.3))",
      });
    }

    return styles;
  }, [
    checkedKingSquare,
    confirmedGame.lastMove,
    legalDestinations,
    selectedSquare,
    stagedDestination,
  ]);

  const attemptMove = (fromSquare: string, toSquare: string): void => {
    if (!isActive || pendingPromotion !== null) {
      return;
    }

    const candidates = position
      .moves({ square: fromSquare as Square, verbose: true })
      .filter((move) => move.to === toSquare);

    if (candidates.length === 0) {
      return;
    }

    setSelectedSquare(fromSquare);
    setStagedDestination(toSquare);

    if (candidates.some((move) => move.promotion !== undefined)) {
      setPendingPromotion([fromSquare, toSquare]);
      return;
    }

    onMoveIntent({ fromSquare, toSquare });
  };

  const selectSquare = (square: string): void => {
    if (!isChessboardSquare(square)) {
      return;
    }

    const piece = position.get(square);

    if (piece === undefined || piece.color !== position.turn()) {
      setSelectedSquare(null);
      setStagedDestination(null);
      return;
    }

    const moves = position.moves({
      square,
      verbose: true,
    });

    if (moves.length === 0) {
      setSelectedSquare(null);
      setStagedDestination(null);
      return;
    }

    setSelectedSquare(square);
    setStagedDestination(null);
  };

  const handleSquareClick = (square: string): void => {
    if (
      !isChessboardSquare(square) ||
      !isActive ||
      pendingPromotion !== null
    ) {
      return;
    }

    if (selectedSquare === square) {
      setSelectedSquare(null);
      setStagedDestination(null);
      return;
    }

    if (selectedSquare !== null && legalDestinations.has(square)) {
      attemptMove(selectedSquare, square);
      return;
    }

    selectSquare(square);
  };

  const completePromotion = (promotion: PromotionPiece): void => {
    const stagedMove = pendingPromotion;
    if (stagedMove === null) {
      return;
    }

    const [fromSquare, toSquare] = stagedMove;
    setPendingPromotion(null);
    setSelectedSquare(fromSquare);
    setStagedDestination(toSquare);
    onMoveIntent({ fromSquare, toSquare, promotion });
  };

  return (
    <div
      aria-label="Chess board"
      style={{ width: "100%", maxWidth: 640, marginInline: "auto" }}
    >
      <Chessboard
        position={confirmedGame.fen}
        boardOrientation={orientation}
        arePiecesDraggable={isActive && pendingPromotion === null}
        customDarkSquareStyle={{ backgroundColor: "#AB7A53" }}
        customLightSquareStyle={{ backgroundColor: "#EED8B5" }}
        customSquareStyles={squareStyles}
        onSquareClick={handleSquareClick}
        onPieceDrop={(sourceSquare, targetSquare) => {
          attemptMove(sourceSquare, targetSquare);
          return false;
        }}
      />
      {pendingPromotion !== null && (
        <PromotionDialog
          stagedMove={{
            fromSquare: pendingPromotion[0],
            toSquare: pendingPromotion[1],
          }}
          choosePromotion={completePromotion}
        />
      )}
    </div>
  );
}
