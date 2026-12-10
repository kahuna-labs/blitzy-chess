import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactElement,
} from "react";

import { SharedRuntimeConfig_A } from "../../config/sharedRuntimeConfig";
import { BrowserClientRuntime } from "../../runtime/BrowserClientRuntime";
import { MoveHistory } from "../game/MoveHistory";
import { ThreeDimensionalBoard } from "../board/ThreeDimensionalBoard";
import { TwoDimensionalBoard } from "../board/TwoDimensionalBoard";
import { useLocation } from "react-router-dom";
import type {
  SelfPlayAdvanceBrowserBridge,
  SelfPlayConfirmedPlyDomSignal,
} from "../../contracts/selfPlay";
import type {
  AiMoveAnalysis,
  ChessColor,
  ChessMove,
  ConfirmedAiMoveAnalysis,
  GameSnapshotStatus,
} from "../../types/domain";
import type {
  BrowserSocketState,
  ConfirmedGameClientProjection,
} from "../../types/clientRuntime";
import "../../styles/application.css";
import sharedConfig from "../../../../shared/config.json";

declare global {
  interface Window {
    __chessSelfPlay?: SelfPlayAdvanceBrowserBridge["window"]["__chessSelfPlay"];
  }
}

type BoardRenderer = "2d" | "3d";

function connectionLabel(state: BrowserSocketState): string {
  switch (state) {
    case "pending":
      return "Connecting to the game server…";
    case "ready":
      return "Connected";
    case "unavailable":
      return "Game connection unavailable";
  }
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
      return `${status.winnerColor === "white" ? "White" : "Black"} wins by disconnect forfeit`;
  }
}

function moveNotation(move: ChessMove): string {
  return `${move.fromSquare}${move.toSquare}${move.promotion ?? ""}`;
}

//  Analysis is presentation-only and belongs to the confirmed session and ply it describes.
function matchingAnalysis(
  game: ConfirmedGameClientProjection | null,
  latest: ConfirmedAiMoveAnalysis | null,
): AiMoveAnalysis | null {
  if (
    game === null ||
    latest === null ||
    latest.sessionId !== game.sessionId ||
    latest.ply !== game.ply
  ) {
    return null;
  }

  return latest.analysis;
}

export function SelfPlayView(): ReactElement {
  //  Use the validated shared browser configuration for the socket and self-play tier.
  const configuration = useMemo(
    () => SharedRuntimeConfig_A.loadFrontendValues(),
    [],
  );
  const runtime = useMemo(
    () => new BrowserClientRuntime(configuration),
    [configuration],
  );

  const subscribe = useCallback(
    (listener: () => void) => runtime.subscribe(listener),
    [runtime],
  );
  const getProjection = useCallback(
    () => runtime.getProjection(),
    [runtime],
  );
  const projection = useSyncExternalStore(
    subscribe,
    getProjection,
    getProjection,
  );

  const [renderer, setRenderer] = useState<BoardRenderer>("2d");
  const [orientation, setOrientation] = useState<ChessColor>("white");
  const startRequested = useRef(false);
  const game = projection.confirmedGame;
  const { search } = useLocation();
  const recordingMode = new URLSearchParams(search).get("mode") === "recording";
  const analysis = matchingAnalysis(game, projection.latestAnalysis);

  useEffect(() => {
    runtime.openGameSocket();
    return () => runtime.closeGameSocket();
  }, [runtime]);

  useEffect(() => {
    if (
      recordingMode ||
      game === null ||
      game.status.kind !== "active" ||
      projection.gameConnectionState !== "ready"
    ) {
      return;
    }

    const timer = window.setTimeout(() => {
      runtime.advanceSelfPlay(game.sessionId, game.ply);
    }, sharedConfig.SELF_PLAY_MOVE_DELAY_MS);

    return () => window.clearTimeout(timer);
  }, [recordingMode, runtime, game, projection.gameConnectionState]);

  useEffect(() => {
    if (
      projection.gameConnectionState !== "ready" ||
      projection.confirmedGame !== null ||
      startRequested.current
    ) {
      return;
    }

    startRequested.current = true;
    runtime.start_game(configuration.selfPlayAiTier);
  }, [
    configuration.selfPlayAiTier,
    projection.confirmedGame,
    projection.gameConnectionState,
    runtime,
  ]);

  //  The bridge forwards the runner's observed session and ply; pacing remains runner-owned.
  useLayoutEffect(() => {
    const bridge: SelfPlayAdvanceBrowserBridge["window"]["__chessSelfPlay"] = {
      advance(session_id, confirmed_ply) {
        runtime.advanceSelfPlay(session_id, confirmed_ply);
      },
    };

    window.__chessSelfPlay = bridge;

    return () => {
      if (window.__chessSelfPlay === bridge) {
        delete window.__chessSelfPlay;
      }
    };
  }, [runtime]);

  const toggleOrientation = useCallback((): void => {
    //  Orientation belongs to this view and never changes confirmed game state.
    setOrientation((current) => (current === "white" ? "black" : "white"));
  }, []);

  //  The runner-facing marker is derived only from the server-confirmed projection.
  const markerSignal: SelfPlayConfirmedPlyDomSignal | null =
    game === null
      ? null
      : {
          selector: "#self-play-view[data-session-id][data-confirmed-ply]",
          attributes: {
            "data-session-id": game.sessionId,
            "data-confirmed-ply": String(game.ply),
          },
        };

  //  The same confirmed projection is presented through the selected renderer; 2D is the default.
  return (
    <main
      id="self-play-view"
      className="game-screen"
      aria-label="Self-play"
      {...(markerSignal === null ? {} : markerSignal.attributes)}
    >
      <header className="game-screen__header">
        <div>
          <h1 className="screen-title">Self-play</h1>
          <p className="screen-description">{connectionLabel(projection.gameConnectionState)}</p>
        </div>
      </header>

      {game === null ? (
        <section className="game-side-panel" aria-live="polite">
          <p>
            {projection.startupPending
              ? "Starting self-play…"
              : runtime.getStartupFailureCode() !== null
                ? `Game startup failed (${runtime.getStartupFailureCode()}).`
                : "Waiting for a confirmed game position."}
          </p>
        </section>
      ) : (
        <div className="game-layout">
          <section className="game-board-column" aria-label="Self-play board">
            <div className="board-presentation-controls" role="group" aria-label="Board renderer">
              <button
                type="button"
                className="board-control-button"
                aria-pressed={renderer === "2d"}
                onClick={() => setRenderer("2d")}
              >
                2D board
              </button>
              <button
                type="button"
                className="board-control-button"
                aria-pressed={renderer === "3d"}
                onClick={() => setRenderer("3d")}
              >
                3D board
              </button>
              <button
                type="button"
                className="board-control-button board-control-button--icon"
                aria-label="Flip board"
                title="Flip board"
                aria-pressed={orientation === "black"}
                onClick={toggleOrientation}
              >
                <span aria-hidden="true">↻</span>
              </button>
            </div>

            <div className="game-board-region">
              {renderer === "2d" ? (
                <TwoDimensionalBoard
                  confirmedGame={game}
                  orientation={orientation}
                  interactionDisabled
                  onMoveIntent={() => undefined}
                />
              ) : (
                <ThreeDimensionalBoard
                  confirmedGame={game}
                  orientation={orientation}
                  interactionDisabled
                  onMoveIntent={(move) => runtime.submitMove(move)}
                />
              )}
            </div>
          </section>

          <aside className="game-side-panel">
            <section className="game-panel__section" aria-label="Game status">
              <h2 className="game-panel__heading">Game status</h2>
              <p>
                <span className="game-status" data-status={game.status.kind}>
                  {statusLabel(game.status)}
                </span>
              </p>
              <p className="game-panel__row">
                <span className="game-panel__label">Session</span>
                <span className="game-panel__value">{game.sessionId}</span>
              </p>
              <p className="game-panel__row">
                <span className="game-panel__label">Confirmed ply</span>
                <span className="game-panel__value">{game.ply}</span>
              </p>
              <p className="game-panel__row">
                <span className="game-panel__label">Side to move</span>
                <span className="game-panel__value">
                  {game.sideToMove === "white" ? "White" : "Black"}
                </span>
              </p>
            </section>

            <section className="game-panel__section" aria-label="Move history">
              <h2 className="game-panel__heading">Move history</h2>
              <MoveHistory sanHistory={game.sanHistory} />
            </section>

            {analysis !== null && (
              <section className="game-panel__section" aria-label="AI move analysis">
                <h2 className="game-panel__heading">Move analysis</h2>
                <p className="whitespace-pre-wrap">{analysis.why}</p>

                <dl className="game-panel__section">
                  <div className="game-panel__row">
                    <dt className="game-panel__label">Material</dt>
                    <dd className="game-panel__value">{analysis.evaluation.materialCp} cp</dd>
                  </div>
                  <div className="game-panel__row">
                    <dt className="game-panel__label">Piece-square</dt>
                    <dd className="game-panel__value">{analysis.evaluation.pieceSquareCp} cp</dd>
                  </div>
                  <div className="game-panel__row">
                    <dt className="game-panel__label">Pawn structure</dt>
                    <dd className="game-panel__value">{analysis.evaluation.pawnStructureCp} cp</dd>
                  </div>
                  <div className="game-panel__row">
                    <dt className="game-panel__label">King safety</dt>
                    <dd className="game-panel__value">{analysis.evaluation.kingSafetyCp} cp</dd>
                  </div>
                  <div className="game-panel__row">
                    <dt className="game-panel__label">Mobility</dt>
                    <dd className="game-panel__value">{analysis.evaluation.mobilityCp} cp</dd>
                  </div>
                  <div className="game-panel__row">
                    <dt className="game-panel__label">Total</dt>
                    <dd className="game-panel__value">{analysis.evaluation.totalCp} cp</dd>
                  </div>
                </dl>

                {analysis.alternatives.length > 0 && (
                  <div className="game-panel__section">
                    <h3 className="game-panel__heading">Alternatives</h3>
                    <ol>
                      {analysis.alternatives.map((alternative) => (
                        <li key={moveNotation(alternative.move)}>
                          {moveNotation(alternative.move)} — {alternative.scoreCp} cp
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </section>
            )}
          </aside>
        </div>
      )}
    </main>
  );
}

//
