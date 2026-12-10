import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { ReactElement } from "react";
import { Chess } from "chess.js";
import type { PieceSymbol } from "chess.js";

import { BrowserClientRuntime } from "../../runtime/BrowserClientRuntime";
import { ChessJsDisplayMirror } from "../../chess/ChessJsDisplayMirror";
import type { IMultiplayerGameScreen } from "../../contracts/interfaces";
import type { MultiplayerWebSocketServerMessage } from "../../contracts/websocket";
import type {
  BrowserGameClientRuntimeProjection,
  BrowserSocketState,
  ConfirmedGameClientProjection,
  MultiplayerClientRoomProjection,
  RoomRestorationState,
} from "../../types/clientRuntime";
import type { ChessColor, ChessMove, GameSnapshotStatus } from "../../types/domain";
import { MoveHistory } from "../game/MoveHistory";
import {
  calculateMaterialDifferential,
  formatMaterialDifferential,
} from "../game/material";
import { ThreeDimensionalBoard } from "../board/ThreeDimensionalBoard";
import { TwoDimensionalBoard } from "../board/TwoDimensionalBoard";
import "../../styles/application.css";

type BoardPresentation = "two_dimensional" | "three_dimensional";

interface MultiplayerGameScreenProps {
  runtime: BrowserClientRuntime;
}

interface CapturedPiece {
  color: ChessColor;
  capturedBy: ChessColor;
  piece: PieceSymbol;
}

const PIECE_GLYPHS: Record<ChessColor, Record<string, string>> = {
  white: {
    p: "♙",
    n: "♘",
    b: "♗",
    r: "♖",
    q: "♕",
  },
  black: {
    p: "♟",
    n: "♞",
    b: "♝",
    r: "♜",
    q: "♛",
  },
};

function connectionDescription(state: BrowserSocketState): string {
  switch (state) {
    case "pending":
      return "Connecting";
    case "ready":
      return "Connected";
    case "unavailable":
      return "Disconnected";
  }
}

function restorationDescription(state: RoomRestorationState): string {
  switch (state) {
    case "pending":
      return "Room restoration pending";
    case "restored":
      return "Room state restored";
    case "failed":
      return "Room restoration failed";
  }
}

function colorDescription(color: ChessColor): string {
  return color === "white" ? "White" : "Black";
}

function gameStatusDescription(
  game: ConfirmedGameClientProjection,
  isCheck: boolean,
): string {
  const status: GameSnapshotStatus = game.status;

  switch (status.kind) {
    case "active":
      return `${colorDescription(game.sideToMove)} to move${isCheck ? " — check" : ""}`;
    case "checkmate":
      return "Checkmate";
    case "stalemate":
      return "Stalemate";
    case "draw":
      return "Draw";
    case "resignation":
      return "Resignation";
    case "disconnect_forfeit":
      return `Disconnect forfeit — ${colorDescription(status.winnerColor)} wins`;
  }
}

function replayCapturedPieces(sanHistory: readonly string[]): CapturedPiece[] {
  const replay = new Chess();
  const capturedPieces: CapturedPiece[] = [];

  for (const san of sanHistory) {
    const move = replay.move(san);

    if (move.captured !== undefined) {
      capturedPieces.push({
        color: move.color === "w" ? "black" : "white",
        capturedBy: move.color === "w" ? "white" : "black",
        piece: move.captured,
      });
    }
  }

  return capturedPieces;
}

function isRoomSnapshot(
  message: MultiplayerWebSocketServerMessage | null,
): message is Extract<
  MultiplayerWebSocketServerMessage,
  { type: "room.snapshot" }
> {
  return message !== null && message.type === "room.snapshot";
}

function initialAuthorizedRoomId(runtime: BrowserClientRuntime): string | null {
  const latestMessage = runtime.getLatestMultiplayerMessage();
  return isRoomSnapshot(latestMessage) ? latestMessage.room_id : null;
}

export function MultiplayerGameScreen({
  runtime,
}: MultiplayerGameScreenProps): ReactElement {
  const subscribe = useCallback(
    (listener: () => void) => runtime.subscribe(listener),
    [runtime],
  );
  const getProjection = useCallback(
    (): BrowserGameClientRuntimeProjection => runtime.getProjection(),
    [runtime],
  );
  const getLatestMessage = useCallback(
    (): MultiplayerWebSocketServerMessage | null =>
      runtime.getLatestMultiplayerMessage(),
    [runtime],
  );
  const getRestoreFailureCode = useCallback(
    () => runtime.getRoomRestorationFailureCode(),
    [runtime],
  );
  const getGameOperationFeedback = useCallback(
    () => runtime.getGameOperationFeedback(),
    [runtime],
  );

  const projection = useSyncExternalStore(
    subscribe,
    getProjection,
    getProjection,
  );
  const latestMessage = useSyncExternalStore(
    subscribe,
    getLatestMessage,
    getLatestMessage,
  );
  const restoreFailureCode = useSyncExternalStore(
    subscribe,
    getRestoreFailureCode,
    getRestoreFailureCode,
  );
  const gameOperationFeedback = useSyncExternalStore(
    subscribe,
    getGameOperationFeedback,
    getGameOperationFeedback,
  );

  const [presentation, setPresentation] =
    useState<BoardPresentation>("two_dimensional");
  const [orientation, setOrientation] = useState<ChessColor>("white");
  const [boardInteractionRevision, setBoardInteractionRevision] = useState(0);
  const [authorizedRoomId, setAuthorizedRoomId] = useState<string | null>(() =>
    initialAuthorizedRoomId(runtime),
  );
  const previousMessageRef = useRef(latestMessage);

  // The existing runtime owns the socket lifecycle and exposes its connection state.
  useEffect(() => {
    runtime.openMultiplayerSocket();
  }, [runtime]);

  useEffect(() => {
    if (previousMessageRef.current === latestMessage) {
      return;
    }

    previousMessageRef.current = latestMessage;

    if (isRoomSnapshot(latestMessage)) {
      setAuthorizedRoomId((current) =>
        current === latestMessage.room_id ? current : latestMessage.room_id,
      );
      return;
    }

    if (
      latestMessage !== null &&
      (latestMessage.type === "room.created" ||
        latestMessage.type === "room.joined")
    ) {
      setAuthorizedRoomId((current) => (current === null ? current : null));
    }

    // A rejection clears only the active renderer's staged interaction.
    if (latestMessage?.type === "room.move_rejected") {
      setBoardInteractionRevision((revision) => revision + 1);
    }
  }, [latestMessage]);

  const room: MultiplayerClientRoomProjection | null =
    projection.multiplayerRoom;
  const confirmedGame =
    room !== null && authorizedRoomId === room.roomId
      ? projection.confirmedGame
      : null;

  const displayPosition = useMemo(
    () =>
      confirmedGame === null
        ? null
        : new ChessJsDisplayMirror().rebuildFromFen(confirmedGame.fen),
    [confirmedGame?.fen],
  );
  const isCheck =
    confirmedGame?.status.kind === "active" &&
    displayPosition !== null &&
    displayPosition.isCheck();

  const capturedPieces = useMemo(
    () =>
      confirmedGame === null
        ? []
        : replayCapturedPieces(confirmedGame.sanHistory),
    [confirmedGame],
  );
  const materialDifferential =
    confirmedGame === null
      ? null
      : calculateMaterialDifferential(
          capturedPieces
            .filter((capture) => capture.capturedBy === "white")
            .map((capture) => capture.piece),
          capturedPieces
            .filter((capture) => capture.capturedBy === "black")
            .map((capture) => capture.piece),
        );

  const connectionState = projection.multiplayerConnectionState;

  function renderMoveAvailability(): boolean {
    return (
      room !== null &&
      confirmedGame !== null &&
      connectionState === "ready" &&
      room.restorationState === "restored" &&
      confirmedGame.status.kind === "active" &&
      !projection.humanMoveInFlight
    );
  }

  const canSubmitMove = renderMoveAvailability();
  const isStale =
    confirmedGame !== null &&
    (connectionState !== "ready" || room?.restorationState !== "restored");

  const toggleOrientation = useCallback((): void => {
    setOrientation((current) => (current === "white" ? "black" : "white"));
  }, []);

  const screenActions = useMemo<IMultiplayerGameScreen>(
    () => ({
      toggleOrientation,
      clearRejectedMoveInteraction: () => {
        setBoardInteractionRevision((revision) => revision + 1);
      },
    }),
    [toggleOrientation],
  );

  function setBoardPresentation(nextPresentation: BoardPresentation): void {
    setPresentation(nextPresentation);
  }

  function handleMoveIntent(move: ChessMove): void {
    if (!renderMoveAvailability()) {
      return;
    }

    try {
      if (!runtime.submitRoomMove(move)) {
        screenActions.clearRejectedMoveInteraction();
      }
    } catch (error) {
      screenActions.clearRejectedMoveInteraction();
      throw error;
    }
  }

  function reconnect(): void {
    runtime.openMultiplayerSocket();
  }

  function retryRoomRestoration(): void {
    if (room !== null) {
      runtime.sendRoomResume(room.roomId, room.participantToken);
    }
  }

  function selectBoardPresentation(): ReactElement | null {
    if (confirmedGame === null) {
      return null;
    }

    if (presentation === "two_dimensional") {
      return (
        <TwoDimensionalBoard
          key={`2d-${boardInteractionRevision}`}
          confirmedGame={confirmedGame}
          orientation={orientation}
          interactionDisabled={!canSubmitMove}
          onMoveIntent={handleMoveIntent}
        />
      );
    }

    return (
      <ThreeDimensionalBoard
        key={`3d-${boardInteractionRevision}`}
        confirmedGame={confirmedGame}
        orientation={orientation}
        interactionDisabled={!canSubmitMove}
        onMoveIntent={handleMoveIntent}
      />
    );
  }

  function renderConfirmedRoomOutcome(): ReactElement | null {
    if (confirmedGame === null || confirmedGame.status.kind === "active") {
      return null;
    }

    return (
      <div className="result-overlay" role="status" aria-live="polite">
        <div className="result-overlay__card">
          <p className="result-overlay__title">
            {gameStatusDescription(confirmedGame, false)}
          </p>
        </div>
      </div>
    );
  }

  const statusText =
    confirmedGame === null
      ? "Waiting for an authorized room snapshot."
      : gameStatusDescription(confirmedGame, isCheck);

  // Presentation and orientation are screen-owned and survive renderer changes.
  return (
    <main className="game-screen">
      <header className="game-screen__header screen-header">
        <div>
          <h1 className="screen-title">Multiplayer game</h1>
          <p className="screen-description">
            Connection: {connectionDescription(connectionState)}
          </p>
          {room !== null && (
            <p className="screen-description">
              {restorationDescription(room.restorationState)}
            </p>
          )}
        </div>

        <div className="board-presentation-controls" role="group" aria-label="Board presentation">
          <button
            type="button"
            className="board-control-button"
            aria-pressed={presentation === "two_dimensional"}
            onClick={() => setBoardPresentation("two_dimensional")}
          >
            2D board
          </button>
          <button
            type="button"
            className="board-control-button"
            aria-pressed={presentation === "three_dimensional"}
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
            onClick={toggleOrientation}
          >
            <span aria-hidden="true">↻</span>
          </button>
        </div>
      </header>

      {connectionState === "unavailable" && (
        <button className="game-button" type="button" onClick={reconnect}>
          Reconnect
        </button>
      )}

      {room === null ? (
        <p className="feedback-message" role="status">
          No active multiplayer room is available.
        </p>
      ) : (
        <>
          {room.restorationState === "failed" &&
            connectionState === "ready" && (
              <div className="feedback-toast" data-kind="error" role="alert">
                <span className="feedback-toast__icon" aria-hidden="true">!</span>
                <div className="feedback-toast__body">
                  <p>
                    Room restoration failed
                    {restoreFailureCode === null ? "." : ` (${restoreFailureCode}).`}
                  </p>
                  <button
                    className="game-button game-button--quiet"
                    type="button"
                    onClick={retryRoomRestoration}
                  >
                    Retry room restoration
                  </button>
                </div>
              </div>
            )}

          {isStale && confirmedGame !== null && (
            <p className="stale-state-notice" role="status" aria-live="polite">
              Showing the last authorized snapshot. It may be stale until room
              restoration completes.
            </p>
          )}

          <div className="game-layout">
            <section className="game-board-column" aria-label="Multiplayer chess board">
              <div className="game-board-region">
                {confirmedGame === null ? (
                  <p className="feedback-message" role="status">
                    Waiting for an authorized room snapshot.
                  </p>
                ) : (
                  <>
                    {selectBoardPresentation()}
                    {renderConfirmedRoomOutcome()}
                  </>
                )}
              </div>

              <p className="feedback-message" role="status" aria-live="polite">
                {canSubmitMove
                  ? "Moves are available."
                  : "Moves are unavailable until the connection and room restoration are ready."}
              </p>
              {gameOperationFeedback === "move_rejected" && (
                <p className="feedback-toast" data-kind="error" role="alert">
                  <span className="feedback-toast__icon" aria-hidden="true">!</span>
                  The move was rejected. The confirmed position is unchanged.
                </p>
              )}
            </section>

            <aside className="game-side-panel">
              <section className="game-panel__section" aria-label="Game status">
                <h2 className="game-panel__heading">Game status</h2>
                <p className="game-panel__value" aria-live="polite">
                  {statusText}
                </p>
                {projection.humanMoveInFlight && (
                  <p className="game-panel__value" aria-live="polite">
                    Submitting your move…
                  </p>
                )}
              </section>

              <section className="game-panel__section" aria-label="Captured pieces">
                <h2 className="game-panel__heading">Captured pieces</h2>
                <p className="game-panel__label">Captured from White</p>
                <p className="captured-pieces" aria-label="Pieces captured from White">
                  {capturedPieces
                    .filter((piece) => piece.color === "white")
                    .map((piece, index) => (
                      <span key={`white-${index}`}>
                        {PIECE_GLYPHS.white[piece.piece]}
                      </span>
                    ))}
                </p>
                <p className="game-panel__label">Captured from Black</p>
                <p className="captured-pieces" aria-label="Pieces captured from Black">
                  {capturedPieces
                    .filter((piece) => piece.color === "black")
                    .map((piece, index) => (
                      <span key={`black-${index}`}>
                        {PIECE_GLYPHS.black[piece.piece]}
                      </span>
                    ))}
                </p>
                <div className="game-panel__row">
                  <span className="game-panel__label">Material differential</span>
                  <span className="material-differential">
                    {materialDifferential === null
                      ? "Unavailable"
                      : formatMaterialDifferential(materialDifferential)}
                  </span>
                </div>
              </section>

              <section className="game-panel__section" aria-label="Move history">
                <h2 className="game-panel__heading">Move history</h2>
                {confirmedGame === null ? (
                  <p className="game-panel__label">
                    No authorized move history is available.
                  </p>
                ) : (
                  <MoveHistory sanHistory={confirmedGame.sanHistory} />
                )}
              </section>
            </aside>
          </div>
        </>
      )}
    </main>
  );
}

// 
// 
