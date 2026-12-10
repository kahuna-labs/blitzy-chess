import * as React from "react";
import { MoveHistory } from "../game/MoveHistory";
import { ThreeDimensionalBoard } from "../board/ThreeDimensionalBoard";
import { TwoDimensionalBoard } from "../board/TwoDimensionalBoard";
import type {
  IAiGameScreen,
  IBrowserClientRuntime,
} from "../../contracts/interfaces";
import type { BrowserGameClientRuntimeProjection } from "../../types/clientRuntime";
import type {
  ChessColor,
  ChessMove,
  GameSnapshotStatus,
} from "../../types/domain";

type Renderer = "2d" | "3d";

interface AiGameScreenReactiveProps {
  projection: BrowserGameClientRuntimeProjection;
  runtime: IBrowserClientRuntime;
  screen: IAiGameScreen;
}

function colorLabel(color: ChessColor): string {
  return color === "white" ? "White" : "Black";
}

function terminalStatusLabel(status: GameSnapshotStatus): string {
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

function moveUci(move: ChessMove): string {
  return `${move.fromSquare}${move.toSquare}${move.promotion ?? ""}`;
}

export function AiGameScreenReactive({
  projection,
  runtime,
  screen,
}: AiGameScreenReactiveProps): React.ReactElement {
  const [renderer, setRenderer] = React.useState<Renderer>("2d");
  const [orientation, setOrientation] = React.useState<ChessColor>("white");
  const game = projection.confirmedGame;

  if (game === null) {
    return (
      <main className="mx-auto w-full max-w-6xl p-4">
        <section
          aria-live="polite"
          className="rounded bg-[#1e1e1e] p-6 text-white"
        >
          <h1 className="text-xl font-semibold">AI game</h1>
          <p className="mt-2">
            {projection.startupPending
              ? "Starting game…"
              : "Waiting for a confirmed game position."}
          </p>
        </section>
      </main>
    );
  }

  const terminal = game.status.kind !== "active";
  const interactionDisabled =
    projection.startupPending ||
    projection.humanMoveInFlight ||
    projection.resignationPending ||
    projection.gameConnectionState !== "ready" ||
    terminal;

  const latestAnalysis = projection.latestAnalysis;
  const analysis =
    latestAnalysis !== null &&
    latestAnalysis.sessionId === game.sessionId &&
    latestAnalysis.ply === game.ply
      ? latestAnalysis.analysis
      : null;

  const statusText =
    game.status.kind === "active"
      ? `${colorLabel(game.sideToMove)} to move`
      : terminalStatusLabel(game.status);

  const connectionText =
    projection.gameConnectionState === "ready"
      ? "Connected"
      : projection.gameConnectionState === "pending"
        ? "Connecting…"
        : "Connection unavailable";

  function handleMoveIntent(move: ChessMove): void {
    if (!interactionDisabled) {
      screen.submitMoveIntent(move);
    }
  }

  function handleOrientationToggle(): void {
    screen.toggleOrientation();
    setOrientation((current) => (current === "white" ? "black" : "white"));
  }

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-4 p-4 lg:flex-row">
      <section aria-label="Chess board" className="min-w-0 flex-1">
        <div className="relative mx-auto w-full max-w-[640px]">
          {renderer === "2d" ? (
            <TwoDimensionalBoard
              confirmedGame={game}
              orientation={orientation}
              interactionDisabled={interactionDisabled}
              onMoveIntent={handleMoveIntent}
            />
          ) : (
            <ThreeDimensionalBoard
              confirmedGame={game}
              orientation={orientation}
              interactionDisabled={interactionDisabled}
              onMoveIntent={handleMoveIntent}
            />
          )}

          {terminal && (
            <div
              aria-live="polite"
              className="absolute inset-0 flex items-center justify-center bg-black/60 p-4"
              role="status"
            >
              <p className="rounded bg-[#1e1e1e] px-6 py-4 text-center text-xl font-semibold text-white">
                {statusText}
              </p>
            </div>
          )}
        </div>
      </section>

      <aside className="w-full rounded bg-[#1e1e1e] p-4 text-white lg:w-80">
        <h1 className="text-xl font-semibold">AI game</h1>

        <section aria-label="Game status" className="mt-4">
          <h2 className="font-medium">Status</h2>
          <p aria-live="polite" className="mt-1">
            {statusText}
          </p>
          <p className="mt-1 text-sm text-gray-300">{connectionText}</p>
          {projection.humanMoveInFlight && (
            <p aria-live="polite" className="mt-1 text-sm">
              Submitting your move…
            </p>
          )}
          {projection.resignationPending && (
            <p aria-live="polite" className="mt-1 text-sm">
              Resignation pending…
            </p>
          )}
        </section>

        <section aria-label="Board presentation controls" className="mt-4">
          <div aria-label="Board renderer" className="flex gap-2" role="group">
            <button
              aria-pressed={renderer === "2d"}
              className="rounded border border-gray-500 px-3 py-2 aria-pressed:bg-white aria-pressed:text-black"
              onClick={() => setRenderer("2d")}
              type="button"
            >
              2D board
            </button>
            <button
              aria-pressed={renderer === "3d"}
              className="rounded border border-gray-500 px-3 py-2 aria-pressed:bg-white aria-pressed:text-black"
              onClick={() => setRenderer("3d")}
              type="button"
            >
              3D board
            </button>
          </div>

          <button
            aria-label="Flip board orientation"
            aria-pressed={orientation === "black"}
            className="mt-2 rounded border border-gray-500 px-3 py-2"
            onClick={handleOrientationToggle}
            type="button"
          >
            Flip board
          </button>
        </section>

        <section aria-label="Game controls" className="mt-4">
          <button
            className="rounded bg-red-700 px-3 py-2 disabled:cursor-not-allowed disabled:opacity-50"
            disabled={interactionDisabled}
            onClick={() => runtime.requestResignation()}
            type="button"
          >
            Resign
          </button>
        </section>

        <section aria-label="Move history" className="mt-6">
          <h2 className="mb-2 font-medium">Move history</h2>
          <MoveHistory sanHistory={game.sanHistory} />
        </section>

        {analysis !== null && (
          <section aria-label="AI move analysis" className="mt-6">
            <h2 className="font-medium">AI analysis</h2>
            <p className="mt-2 whitespace-pre-wrap">{analysis.why}</p>

            <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
              <dt>Material</dt>
              <dd>{analysis.evaluation.materialCp} cp</dd>
              <dt>Piece-square</dt>
              <dd>{analysis.evaluation.pieceSquareCp} cp</dd>
              <dt>Pawn structure</dt>
              <dd>{analysis.evaluation.pawnStructureCp} cp</dd>
              <dt>King safety</dt>
              <dd>{analysis.evaluation.kingSafetyCp} cp</dd>
              <dt>Mobility</dt>
              <dd>{analysis.evaluation.mobilityCp} cp</dd>
              <dt>Total</dt>
              <dd>{analysis.evaluation.totalCp} cp</dd>
            </dl>

            {analysis.alternatives.length > 0 && (
              <div className="mt-4">
                <h3 className="text-sm font-medium">Alternatives</h3>
                <ol className="mt-1 list-inside list-decimal text-sm">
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
    </main>
  );
}
