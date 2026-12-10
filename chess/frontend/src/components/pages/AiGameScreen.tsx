import { useCallback, useMemo, useState, useSyncExternalStore } from "react";
import type { ReactElement } from "react";
import { Chess } from "chess.js";
import type { PieceSymbol } from "chess.js";
import { useNavigate } from "react-router-dom";

import { ChessJsDisplayMirror } from "../../chess/ChessJsDisplayMirror";
import type { IAiGameScreen } from "../../contracts/interfaces";
import type { BrowserGameClientRuntimeProjection } from "../../types/clientRuntime";
import type {
  ChessColor,
  ChessMove,
  ConfirmedAiMoveAnalysis,
  EvaluationComponentsCp,
  GameSnapshotStatus,
} from "../../types/domain";
import { BrowserClientRuntime } from "../../runtime/BrowserClientRuntime";
import "../../styles/application.css";
import { ThreeDimensionalBoard } from "../board/ThreeDimensionalBoard";
import { TwoDimensionalBoard } from "../board/TwoDimensionalBoard";
import { MoveHistory } from "../game/MoveHistory";
import { ROUTE_REGISTRY } from "../../navigation/routeRegistry";
import {
  calculateMaterialDifferential,
  formatMaterialDifferential,
} from "../game/material";

type BoardPresentation = "two_dimensional" | "three_dimensional";

type CaptureSummary = {
  capturedByWhite: readonly PieceSymbol[];
  capturedByBlack: readonly PieceSymbol[];
  materialDifferential: number;
};

type AiGamePresentation = {
  game: NonNullable<BrowserGameClientRuntimeProjection["confirmedGame"]>;
  checked: boolean;
  captures: CaptureSummary;
};

const PIECE_GLYPHS: Record<ChessColor, Record<PieceSymbol, string>> = {
  white: {
    p: "♙",
    n: "♘",
    b: "♗",
    r: "♖",
    q: "♕",
    k: "♔",
  },
  black: {
    p: "♟",
    n: "♞",
    b: "♝",
    r: "♜",
    q: "♛",
    k: "♚",
  },
};

function isChessMove(value: unknown): value is ChessMove {
  if (
    typeof value !== "object" ||
    value === null ||
    !("fromSquare" in value) ||
    !("toSquare" in value) ||
    typeof value.fromSquare !== "string" ||
    typeof value.toSquare !== "string"
  ) {
    return false;
  }

  return (
    !("promotion" in value) ||
    value.promotion === undefined ||
    value.promotion === "q" ||
    value.promotion === "r" ||
    value.promotion === "b" ||
    value.promotion === "n"
  );
}

function collectCaptures(sanHistory: readonly string[]): CaptureSummary {
  const replay = new Chess();
  const capturedByWhite: PieceSymbol[] = [];
  const capturedByBlack: PieceSymbol[] = [];

  for (const san of sanHistory) {
    const move = replay.move(san);

    if (move.captured !== undefined) {
      if (move.color === "w") {
        capturedByWhite.push(move.captured);
      } else {
        capturedByBlack.push(move.captured);
      }
    }
  }

  return {
    capturedByWhite,
    capturedByBlack,
    materialDifferential: calculateMaterialDifferential(
      capturedByWhite,
      capturedByBlack,
    ),
  };
}

function formatCapturedPieces(
  pieces: readonly PieceSymbol[],
  capturer: ChessColor,
): string {
  const capturedColor: ChessColor = capturer === "white" ? "black" : "white";
  const glyphs = pieces.map((piece) => PIECE_GLYPHS[capturedColor][piece]);

  return glyphs.length === 0 ? "None" : glyphs.join(" ");
}

function colorLabel(color: ChessColor): string {
  return color === "white" ? "White" : "Black";
}

function statusLabel(status: GameSnapshotStatus): string {
  switch (status.kind) {
    case "active":
      return "Active";
    case "checkmate":
      return "Checkmate";
    case "stalemate":
      return "Stalemate";
    case "draw":
      return "Draw";
    case "resignation":
      return "Resignation";
    case "disconnect_forfeit":
      return `${colorLabel(status.winnerColor)} wins by disconnect forfeit`;
  }
}

function connectionLabel(
  state: BrowserGameClientRuntimeProjection["gameConnectionState"],
): string {
  switch (state) {
    case "pending":
      return "Connecting…";
    case "ready":
      return "Connected";
    case "unavailable":
      return "Connection unavailable";
  }
}

function moveUci(move: ChessMove): string {
  return `${move.fromSquare}${move.toSquare}${move.promotion ?? ""}`;
}

function matchingAnalysis(
  game: NonNullable<BrowserGameClientRuntimeProjection["confirmedGame"]>,
  analysis: ConfirmedAiMoveAnalysis | null,
): ConfirmedAiMoveAnalysis["analysis"] | null {
  if (
    analysis === null ||
    analysis.sessionId !== game.sessionId ||
    analysis.ply !== game.ply
  ) {
    return null;
  }

  return analysis.analysis;
}

function evaluationRows(
  evaluation: EvaluationComponentsCp,
): readonly { label: string; value: number }[] {
  return [
    { label: "Material", value: evaluation.materialCp },
    { label: "Piece-square", value: evaluation.pieceSquareCp },
    { label: "Pawn structure", value: evaluation.pawnStructureCp },
    { label: "King safety", value: evaluation.kingSafetyCp },
    { label: "Mobility", value: evaluation.mobilityCp },
    { label: "Total", value: evaluation.totalCp },
  ];
}

export function AiGameScreen({
  runtime,
}: {
  runtime: BrowserClientRuntime;
}): ReactElement {
  const navigate = useNavigate();
  const [boardPresentation, setBoardPresentation] =
    useState<BoardPresentation>("two_dimensional");
  const [orientation, setOrientation] = useState<ChessColor>("white");

  const subscribe = useCallback(
    (onStoreChange: () => void) => runtime.subscribe(onStoreChange),
    [runtime],
  );
  const getProjection = useCallback(() => runtime.getProjection(), [runtime]);
  const projection = useSyncExternalStore(
    subscribe,
    getProjection,
    getProjection,
  ); // 

  const confirmedGame = projection.confirmedGame;
  const presentation = useMemo<AiGamePresentation | null>(() => {
    if (confirmedGame === null) {
      return null;
    }

    const displayPosition = new ChessJsDisplayMirror().rebuildFromFen(
      confirmedGame.fen,
    );

    return {
      game: confirmedGame,
      checked: displayPosition.isCheck(),
      captures: collectCaptures(confirmedGame.sanHistory),
    };
  }, [confirmedGame]);

  const game = presentation?.game ?? null;
  const terminal = game !== null && game.status.kind !== "active";
  const aiThinking =
    game !== null &&
    game.status.kind === "active" &&
    game.sideToMove === "black" &&
    projection.gameConnectionState === "ready";
  const interactionDisabled =
    game === null ||
    terminal ||
    projection.startupPending ||
    projection.humanMoveInFlight ||
    projection.resignationPending ||
    projection.gameConnectionState !== "ready" ||
    aiThinking ||
    (game !== null && game.sideToMove !== "white");

  const screenActions = useMemo<IAiGameScreen>(
    () => ({
      submitMoveIntent(...args: unknown[]): void {
        const [candidate] = args;

        if (!isChessMove(candidate)) {
          throw new TypeError("The board supplied an invalid move intent.");
        }

        runtime.submitMove(candidate);
      },
      toggleOrientation(): void {
        setOrientation((current) =>
          current === "white" ? "black" : "white",
        );
      },
    }),
    [runtime],
  );

  const handleMoveIntent = useCallback(
    (move: ChessMove): void => {
      if (!interactionDisabled) {
        screenActions.submitMoveIntent(move);
      }
    },
    [interactionDisabled, screenActions],
  ); // 

  const handleResign = useCallback((): void => {
    if (game !== null && game.status.kind === "active") {
      runtime.requestResignation();
    }
  }, [game, runtime]); // 

  const handleNewGameControl = (): void => {
    if (!terminal || projection.gameConnectionState !== "ready") {
      return;
    }

    runtime.resetGameForNewGame();
    navigate(ROUTE_REGISTRY.modeSelect.path);
  };

  const analysis =
    game === null
      ? null
      : matchingAnalysis(game, projection.latestAnalysis);

  const statusText =
    game === null
      ? "Waiting for a confirmed game position."
      : game.status.kind === "active"
        ? `${aiThinking ? "AI thinking" : `${colorLabel(game.sideToMove)} to move`}${
            presentation?.checked === true ? " — Check" : ""
          }`
        : statusLabel(game.status);

  return (
    <main className="game-screen">
      <header className="game-screen__header screen-header">
        <div>
          <h1 className="screen-title">AI game</h1>
          <p className="screen-description">
            Play against the AI and review its confirmed decisions.
          </p>
        </div>

        <span
          className="connection-indicator"
          data-state={projection.gameConnectionState}
          role="status"
          aria-live="polite"
        >
          {connectionLabel(projection.gameConnectionState)}
        </span>
      </header>

      <div className="board-presentation-controls" role="group" aria-label="Board presentation">
        <button
          type="button"
          className="board-control-button"
          aria-pressed={boardPresentation === "two_dimensional"}
          onClick={() => setBoardPresentation("two_dimensional")}
        >
          2D board
        </button>
        <button
          type="button"
          className="board-control-button"
          aria-pressed={boardPresentation === "three_dimensional"}
          onClick={() => setBoardPresentation("three_dimensional")}
        >
          3D board
        </button>
        <button
          type="button"
          className="board-control-button board-control-button--icon"
          aria-label="Flip board"
          title="Flip board"
          aria-pressed={orientation === "black"}
          onClick={screenActions.toggleOrientation}
        >
          <span aria-hidden="true">↻</span>
        </button>
      </div>

      <div className="game-layout">
        <section className="game-board-column" aria-label="Chess board">
          <div className="game-board-region">
            {presentation === null ? (
              <p className="stale-state-notice" role="status" aria-live="polite">
                {projection.startupPending
                  ? "Starting game…"
                  : runtime.getStartupFailureCode() !== null
                    ? `Game startup failed (${runtime.getStartupFailureCode()}).`
                    : "Waiting for a confirmed game position."}
              </p>
            ) : (
              <>
                {boardPresentation === "two_dimensional" ? (
                  <TwoDimensionalBoard
                    confirmedGame={presentation.game}
                    orientation={orientation}
                    interactionDisabled={interactionDisabled}
                    onMoveIntent={handleMoveIntent}
                  />
                ) : (
                  <ThreeDimensionalBoard
                    confirmedGame={presentation.game}
                    orientation={orientation}
                    interactionDisabled={interactionDisabled}
                    onMoveIntent={handleMoveIntent}
                  />
                )} {/*  */}

                {terminal && (
                  <div className="result-overlay">
                    <div className="result-overlay__card" role="status" aria-live="polite">
                      <h2 className="result-overlay__title">
                        {statusLabel(presentation.game.status)}
                      </h2>
                      <p className="result-overlay__details">
                        The result is confirmed by the game server.
                      </p>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>

          <p className="game-status mt-3" data-status={game?.status.kind ?? "active"} role="status" aria-live="polite">
            {statusText}
          </p>

        </section>

        <aside className="game-side-panel" aria-label="Game information">
          <section className="game-panel__section">
            <h2 className="game-panel__heading">Game status</h2>
            <div className="game-panel__row">
              <span className="game-panel__label">Position</span>
              <span className="game-panel__value">{statusText}</span>
            </div>
            {aiThinking && (
              <p className="stale-state-notice" role="status" aria-live="polite">
                AI is thinking…
              </p>
            )}
            {projection.humanMoveInFlight && (
              <p className="stale-state-notice" role="status" aria-live="polite">
                Move sent. Waiting for the AI response…
              </p>
            )}
            {projection.resignationPending && (
              <p className="stale-state-notice" role="status" aria-live="polite">
                Resignation pending…
              </p>
            )}
            {runtime.getGameMoveRejected() && (
              <p className="feedback-toast" data-kind="error" role="alert">
                <span className="feedback-toast__icon" aria-hidden="true">!</span>
                The move was rejected. The confirmed position has not changed.
              </p>
            )}
          </section>

          <section className="game-panel__section">
            <h2 className="game-panel__heading">Game controls</h2>
            <div className="game-controls">
              <button
                type="button"
                className="game-button game-button--danger"
                disabled={
                  game === null ||
                  game.status.kind !== "active" ||
                  projection.gameConnectionState !== "ready" ||
                  projection.resignationPending
                }
                onClick={handleResign}
              >
                {projection.resignationPending ? "Resigning…" : "Resign"}
              </button>
              <button
                type="button"
                className="game-button"
                disabled={!terminal || projection.gameConnectionState !== "ready"}
                onClick={handleNewGameControl}
              >
                New game
              </button>
            </div>
          </section>

          {presentation !== null && (
            <>
              <section className="game-panel__section">
                <h2 className="game-panel__heading">Captured pieces</h2>
                <div className="game-panel__row">
                  <span className="game-panel__label">By White</span>
                  <span className="captured-pieces" aria-label="Pieces captured by White">
                    {formatCapturedPieces(
                      presentation.captures.capturedByWhite,
                      "white",
                    )}
                  </span>
                </div>
                <div className="game-panel__row">
                  <span className="game-panel__label">By Black</span>
                  <span className="captured-pieces" aria-label="Pieces captured by Black">
                    {formatCapturedPieces(
                      presentation.captures.capturedByBlack,
                      "black",
                    )}
                  </span>
                </div>
                <div className="game-panel__row">
                  <span className="game-panel__label">Material differential</span>
                  <span className="material-differential">
                    {formatMaterialDifferential(
                      presentation.captures.materialDifferential,
                    )}
                  </span>
                </div>
              </section>

              <section className="game-panel__section" aria-label="Move history">
                <h2 className="game-panel__heading">Move history</h2>
                <MoveHistory sanHistory={presentation.game.sanHistory} />
              </section>
            </>
          )}

          {analysis !== null && (
            <section className="game-panel__section" aria-label="AI move analysis">
              <h2 className="game-panel__heading">AI move analysis</h2>
              <p className="whitespace-pre-wrap">{analysis.why}</p>

              <dl className="game-panel__section">
                {evaluationRows(analysis.evaluation).map(({ label, value }) => (
                  <div className="game-panel__row" key={label}>
                    <dt className="game-panel__label">{label}</dt>
                    <dd className="game-panel__value">{value} cp</dd>
                  </div>
                ))}
              </dl>

              {analysis.alternatives.length > 0 && (
                <div className="game-panel__section">
                  <h3 className="game-panel__heading">Alternatives</h3>
                  <ol className="list-inside list-decimal">
                    {analysis.alternatives.map((alternative) => (
                      <li key={moveUci(alternative.move)}>
                        {moveUci(alternative.move)} — {alternative.scoreCp} cp
                      </li>
                    ))}
                  </ol>
                </div>
              )}
            </section>
          )}
        </aside>
      </div>
    </main>
  );
}

/*  */
