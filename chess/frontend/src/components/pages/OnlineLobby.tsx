import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import type { ReactElement } from "react";

import type { IOnlineLobby } from "../../contracts/interfaces";
import type { MultiplayerWebSocketServerMessage } from "../../contracts/websocket";
import type {
  BrowserGameClientRuntimeProjection,
  BrowserSocketState,
} from "../../types/clientRuntime";
import type { BrowserClientRuntime } from "../../runtime/BrowserClientRuntime";
import { OnlineLobbyReactive } from "./OnlineLobbyReactive";

type OnlineLobbyProps = {
  readonly runtime: BrowserClientRuntime;
  readonly multiplayerGamePath: string;
};

type RoomCreationResult = Extract<
  MultiplayerWebSocketServerMessage,
  { type: "room.created" | "room.operation_failed" }
>;

type RoomAdmissionResult = Extract<
  MultiplayerWebSocketServerMessage,
  { type: "room.joined" | "room.operation_failed" }
>;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requireSingleArgument(args: readonly unknown[]): unknown {
  if (args.length !== 1) {
    throw new TypeError("The lobby callback requires exactly one argument.");
  }

  return args[0];
}

function requireRoomCreationResult(value: unknown): RoomCreationResult {
  if (!isRecord(value) || value.v !== 1) {
    throw new TypeError("Invalid room-creation result.");
  }

  if (
    value.type === "room.created" &&
    typeof value.room_id === "string" &&
    typeof value.room_code === "string" &&
    typeof value.participant_token === "string"
  ) {
    return value as RoomCreationResult;
  }

  if (value.type === "room.operation_failed") {
    return value as RoomCreationResult;
  }

  throw new TypeError("Invalid room-creation result.");
}

function requireRoomAdmissionResult(value: unknown): RoomAdmissionResult {
  if (!isRecord(value) || value.v !== 1) {
    throw new TypeError("Invalid room-admission result.");
  }

  if (
    value.type === "room.joined" &&
    typeof value.room_id === "string" &&
    typeof value.participant_token === "string"
  ) {
    return value as RoomAdmissionResult;
  }

  if (value.type === "room.operation_failed") {
    return value as RoomAdmissionResult;
  }

  throw new TypeError("Invalid room-admission result.");
}

function connectionLabel(state: BrowserSocketState): string {
  switch (state) {
    case "pending":
      return "Connecting";
    case "ready":
      return "Connected";
    case "unavailable":
      return "Unavailable";
  }
}

export function OnlineLobby({
  runtime,
  multiplayerGamePath,
}: OnlineLobbyProps): ReactElement {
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

  const [roomActionsEnabled, setRoomActionsEnabled] = useState(
    projection.multiplayerConnectionState === "ready",
  );

  const lobby = useMemo<IOnlineLobby>(
    () => ({
      enableRoomActions(...args: unknown[]): void {
        const enabled = requireSingleArgument(args);
        if (typeof enabled !== "boolean") {
          throw new TypeError("Room-action readiness must be a boolean.");
        }

        setRoomActionsEnabled(enabled);
      },

      // The reactive component owns visible result feedback; these callbacks validate its message handoff.
      handleRoomCreationResult(...args: unknown[]): void {
        requireRoomCreationResult(requireSingleArgument(args));
      },

      handleRoomAdmissionResult(...args: unknown[]): void {
        requireRoomAdmissionResult(requireSingleArgument(args));
      },
    }),
    [setRoomActionsEnabled],
  );

  const retryConnection = useCallback((): void => {
    runtime.openMultiplayerSocket();
  }, [runtime]);

  //  The shared runtime owns socket lifecycle and connection state; the lobby opens the connection and reflects its readiness without treating it as room membership.
  useEffect(() => {
    return runtime.registerOnlineLobby(lobby);
  }, [runtime, lobby]);

  useEffect(() => {
    runtime.openMultiplayerSocket();
  }, [runtime]);

  //  Forward runtime-dispatched multiplayer results to the reactive lobby; admission navigation uses the route supplied by App.tsx.
  //  The reactive component owns room controls, exact-length join gating, result presentation, and clipboard interaction.
  return (
    <>
      <div className="lobby-connection-shell">
        <p
          className="connection-indicator"
          data-state={projection.multiplayerConnectionState}
          aria-live="polite"
        >
          Multiplayer connection: {connectionLabel(projection.multiplayerConnectionState)}.
          {" "}
          Room actions are {roomActionsEnabled ? "available" : "unavailable"}.
        </p>
        {projection.multiplayerConnectionState === "unavailable" && (
          <button
            type="button"
            className="game-button game-button--quiet"
            onClick={retryConnection}
          >
            <span aria-hidden="true">↻</span>
            Retry connection
          </button>
        )}
      </div>

      <OnlineLobbyReactive
        lobby={lobby}
        runtime={runtime}
        connectionState={projection.multiplayerConnectionState}
        latestMessage={latestMessage}
      activeRoomId={projection.multiplayerRoom?.roomId ?? null}
        multiplayerGamePath={multiplayerGamePath}
      />
    </>
  );
}

//
