import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import type { IOnlineLobby, IBrowserClientRuntime } from "../../contracts/interfaces";
import type { MultiplayerWebSocketServerMessage } from "../../contracts/websocket";
import type { BrowserSocketState } from "../../types/clientRuntime";

type LobbyOperation = "create" | "join";

type LobbyFeedback = {
  kind: "info" | "success" | "error";
  message: string;
};

type OnlineLobbyReactiveProps = {
  lobby: IOnlineLobby;
  runtime: IBrowserClientRuntime;
  connectionState: BrowserSocketState;
  latestMessage: MultiplayerWebSocketServerMessage | null;
  activeRoomId: string | null;
  multiplayerGamePath: string;
};

export function OnlineLobbyReactive({
  lobby,
  runtime,
  connectionState,
  latestMessage,
  activeRoomId,
  multiplayerGamePath,
}: OnlineLobbyReactiveProps) {
  const navigate = useNavigate();
  const [roomCode, setRoomCode] = useState("");
  const [createdRoomCode, setCreatedRoomCode] = useState<string | null>(null);
  const [pendingOperation, setPendingOperation] = useState<LobbyOperation | null>(
    null,
  );
  const [feedback, setFeedback] = useState<LobbyFeedback | null>(null);
  const pendingOperationRef = useRef<LobbyOperation | null>(null);

  useEffect(() => {
    lobby.enableRoomActions(connectionState === "ready");

    if (
      connectionState === "unavailable" &&
      pendingOperationRef.current !== null
    ) {
      pendingOperationRef.current = null;
      setPendingOperation(null);
      setFeedback({
        kind: "error",
        message:
          "Connection lost before the room operation result arrived. Check the room before trying again.",
      });
    }
  }, [connectionState, lobby]);

  useEffect(() => {
    if (latestMessage === null) {
      return;
    }

    switch (latestMessage.type) {
      case "room.created":
        lobby.handleRoomCreationResult(latestMessage);
        pendingOperationRef.current = null;
        setPendingOperation(null);
        setCreatedRoomCode(latestMessage.room_code);
        setFeedback({
          kind: "success",
          message: "Room created. Share this code to invite another player.",
        });
        break;

      case "room.joined":
        lobby.handleRoomAdmissionResult(latestMessage);
        pendingOperationRef.current = null;
        setPendingOperation(null);
        navigate(multiplayerGamePath);
        break;

      case "room.snapshot": {
        if (activeRoomId === latestMessage.room_id) {
          navigate(multiplayerGamePath);
        }
        break;
      }

      case "room.operation_failed": {
        const failedOperation = pendingOperationRef.current;

        if (failedOperation === "create") {
          lobby.handleRoomCreationResult(latestMessage);
        } else if (failedOperation === "join") {
          lobby.handleRoomAdmissionResult(latestMessage);
        }

        pendingOperationRef.current = null;
        setPendingOperation(null);
        setFeedback({
          kind: "error",
          message: "The room operation failed. Please try again.",
        });
        break;
      }

      default:
        break;
    }
  }, [activeRoomId, latestMessage, lobby, multiplayerGamePath, navigate]);

  const actionsDisabled =
    connectionState !== "ready" || pendingOperation !== null;
  const roomCodeLengthIsValid = roomCode.length === 6;

  function createRoom() {
    if (actionsDisabled) {
      return;
    }

    runtime.sendRoomCreate();
    pendingOperationRef.current = "create";
    setPendingOperation("create");
    setCreatedRoomCode(null);
    setFeedback({
      kind: "info",
      message: "Creating room…",
    });
  }

  function joinRoom(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (roomCode.length !== 6) {
      setFeedback({
        kind: "error",
        message: "The room code must contain exactly six characters.",
      });
      return;
    }

    if (actionsDisabled) {
      return;
    }

    runtime.sendRoomJoin(roomCode);
    pendingOperationRef.current = "join";
    setPendingOperation("join");
    setFeedback({
      kind: "info",
      message: "Joining room…",
    });
  }

  async function copyRoomCode(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setFeedback({
        kind: "success",
        message: "Room code copied.",
      });
    } catch {
      setFeedback({
        kind: "error",
        message: "Unable to copy the room code. Please copy it manually.",
      });
    }
  }

  return (
    <main className="screen-shell lobby-screen">
      <header className="lobby-header">
        <p className="eyebrow">Two players · one board</p>
        <h1 className="screen-title">Play online</h1>
        <p className="screen-description">
          Create a room to invite another player, or join with a room code.
        </p>
      </header>

      <div className="lobby-layout">
        <section className="lobby-card" aria-labelledby="create-room-title">
          <div className="lobby-card__topline">
            <span className="lobby-card__index">01</span>
            <span className="lobby-card__icon" aria-hidden="true">＋</span>
          </div>
          <h2 className="lobby-card__title" id="create-room-title">Create a room</h2>
          <p className="lobby-card__description">
            Start a private match and share its six-character code.
          </p>
          <button
            type="button"
            onClick={createRoom}
            disabled={actionsDisabled}
            className="lobby-button lobby-button--primary lobby-button--wide"
          >
            {pendingOperation === "create" ? "Creating room…" : "Create room"}
            <span aria-hidden="true">→</span>
          </button>

          {createdRoomCode !== null && (
            <div className="room-code-panel">
              <div>
                <p className="room-code-panel__label">Room code</p>
                <output className="room-code-panel__value">
                  {createdRoomCode}
                </output>
              </div>
              <button
                type="button"
                onClick={() => void copyRoomCode(createdRoomCode)}
                className="icon-button"
                title="Copy room code"
                aria-label="Copy room code"
              >
                <span aria-hidden="true">⧉</span>
              </button>
            </div>
          )}
        </section>

        <form onSubmit={joinRoom} className="lobby-card lobby-form">
          <div className="lobby-card__topline">
            <span className="lobby-card__index">02</span>
            <span className="lobby-card__icon" aria-hidden="true">↗</span>
          </div>
          <h2 className="lobby-card__title">Join a room</h2>
          <p className="lobby-card__description">
            Enter the code shared by your opponent.
          </p>
          <label htmlFor="room-code" className="lobby-field__label">
            Six-character room code
          </label>
          <input
            id="room-code"
            type="text"
            value={roomCode}
            autoComplete="off"
            aria-describedby="room-code-status"
            aria-invalid={roomCode.length > 0 && !roomCodeLengthIsValid}
            onChange={(event) => {
              setRoomCode(event.currentTarget.value);
              setFeedback(null);
            }}
            className="lobby-field__input lobby-field__input--code"
          />
          <p
            id="room-code-status"
            role="status"
            aria-live="polite"
            className="lobby-field__hint"
            data-valid={roomCodeLengthIsValid}
          >
            {roomCode.length}/6 characters. {roomCodeLengthIsValid
              ? "The code length is valid."
              : "Enter exactly six characters."}
          </p>
          <button
            type="submit"
            disabled={actionsDisabled || !roomCodeLengthIsValid}
            className="lobby-button lobby-button--secondary lobby-button--wide"
          >
            {pendingOperation === "join" ? "Joining room…" : "Join room"}
            <span aria-hidden="true">→</span>
          </button>
        </form>
      </div>

        {feedback !== null && (
          <div
            className="feedback-toast"
            data-kind={feedback.kind}
            role={feedback.kind === "error" ? "alert" : "status"}
            aria-live="polite"
          >
            <span className="feedback-toast__icon" aria-hidden="true">
              {feedback.kind === "error" ? "!" : feedback.kind === "success" ? "✓" : "i"}
            </span>
            {feedback.message}
          </div>
        )}
    </main>
  );
}
