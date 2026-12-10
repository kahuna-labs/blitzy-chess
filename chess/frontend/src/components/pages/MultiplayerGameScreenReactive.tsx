import { useState } from "react";
import type { IMultiplayerGameScreen, IBrowserClientRuntime } from "../../contracts/interfaces";
import type {
  BrowserGameClientRuntimeProjection,
  BrowserSocketState,
  RoomRestorationState,
} from "../../types/clientRuntime";
import type {
  ChessColor,
  ChessMove,
  GameSnapshotStatus,
} from "../../types/domain";
import type { ConfirmedGameClientProjection } from "../../types/clientRuntime";
import { TwoDimensionalBoard } from "../board/TwoDimensionalBoard";
import { ThreeDimensionalBoard } from "../board/ThreeDimensionalBoard";
import { MoveHistory } from "../game/MoveHistory";

type Props = {
  runtime: IBrowserClientRuntime;
  projection: BrowserGameClientRuntimeProjection;
};

type BoardRenderer = "2d" | "3d";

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
      return "Restoring room state";
    case "restored":
      return "Room state restored";
    case "failed":
      return "Room restoration failed";
  }
}

function gameStatusDescription(
  game: ConfirmedGameClientProjection,
): string {
  const status: GameSnapshotStatus = game.status;

  switch (status.kind) {
    case "active":
      return `${game.sideToMove} to move`;
    case "checkmate":
      return "Checkmate";
    case "stalemate":
      return "Stalemate";
    case "draw":
      return "Draw";
    case "resignation":
      return "Resignation";
    case "disconnect_forfeit":
      return `Disconnect forfeit — ${status.winnerColor} wins`;
  }
}

function requestRoomResume(): never {
  // TODO: Add IBrowserClientRuntime.sendRoomResume(room_id, participant_token)
  // and implement it in BrowserClientRuntime before enabling room restoration retries.
  throw new Error("Room restoration retry is unavailable in BrowserClientRuntime.");
}

export function MultiplayerGameScreen({
  runtime,
  projection,
}: Props) {
  const [renderer, setRenderer] = useState<BoardRenderer>("2d");
  const [orientation, setOrientation] = useState<ChessColor>("white");
  const [boardInteractionRevision, setBoardInteractionRevision] = useState(0);

  const room = projection.multiplayerRoom;
  const confirmedGame = room === null ? null : projection.confirmedGame;
  const connectionState = projection.multiplayerConnectionState;

  const canSubmitMove =
    room !== null &&
    confirmedGame !== null &&
    connectionState === "ready" &&
    room.restorationState === "restored" &&
    confirmedGame.status.kind === "active" &&
    !projection.humanMoveInFlight;

  const screenActions: IMultiplayerGameScreen = {
    toggleOrientation: () => {
      setOrientation((current) =>
        current === "white" ? "black" : "white",
      );
    },
    clearRejectedMoveInteraction: () => {
      setBoardInteractionRevision((revision) => revision + 1);
    },
  };

  const handleMoveIntent = (move: ChessMove): void => {
    if (!canSubmitMove) {
      return;
    }

    screenActions.clearRejectedMoveInteraction();
    runtime.submitRoomMove(move);
  };

  return (
    <main className="mx-auto w-full max-w-6xl p-4">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Multiplayer game</h1>
          <p aria-live="polite">
            Connection: {connectionDescription(connectionState)}
          </p>
          {room !== null && (
            <p aria-live="polite">
              {restorationDescription(room.restorationState)}
            </p>
          )}
        </div>

        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            aria-pressed={renderer === "2d"}
            onClick={() => setRenderer("2d")}
          >
            2D board
          </button>
          <button
            type="button"
            aria-pressed={renderer === "3d"}
            onClick={() => setRenderer("3d")}
          >
            3D board
          </button>
          <button
            type="button"
            onClick={screenActions.toggleOrientation}
          >
            Flip board
          </button>
        </div>
      </header>

      {room === null ? (
        <p role="status">No active multiplayer room is available.</p>
      ) : (
        <>
          {room.restorationState === "failed" &&
            connectionState === "ready" && (
              <button type="button" onClick={requestRoomResume}>
                Retry room restoration
              </button>
            )}

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,640px)_minmax(18rem,1fr)]">
            <section aria-label="Multiplayer chess board">
              {confirmedGame === null ? (
                <p role="status">
                  Waiting for an authorized room snapshot.
                </p>
              ) : (
                <>
                  <div
                    aria-disabled={!canSubmitMove}
                    className="mx-auto w-full max-w-[640px]"
                  >
                    {renderer === "2d" ? (
                      <TwoDimensionalBoard
                        key={`2d-${boardInteractionRevision}`}
                        confirmedGame={confirmedGame}
                        orientation={orientation}
                        onMoveIntent={handleMoveIntent}
                      />
                    ) : (
                      <ThreeDimensionalBoard
                        key={`3d-${boardInteractionRevision}`}
                        confirmedGame={confirmedGame}
                        orientation={orientation}
                        onMoveIntent={handleMoveIntent}
                      />
                    )}
                  </div>

                  <p aria-live="polite">
                    {canSubmitMove
                      ? "Moves are available."
                      : "Moves are unavailable until the connection and room restoration are ready."}
                  </p>
                </>
              )}
            </section>

            <aside className="rounded-lg bg-[#1e1e1e] p-4 text-white">
              {confirmedGame === null ? (
                <p>No confirmed game state is available.</p>
              ) : (
                <>
                  <h2 className="text-lg font-semibold">Game status</h2>
                  <p>{gameStatusDescription(confirmedGame)}</p>
                  <MoveHistory sanHistory={confirmedGame.sanHistory} />
                </>
              )}
            </aside>
          </div>
        </>
      )}
    </main>
  );
}
