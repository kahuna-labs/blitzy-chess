import { SharedRuntimeConfig_A } from "../config/sharedRuntimeConfig";
import type {
  IInitialLoadInterface,
  IObservabilityReviewPanel,
  IOnlineLobby,
} from "../contracts/interfaces";
import type {
  CorrelationHeaderValidation,
  GET_api_initial_load,
  HttpJsonSerialization,
  InitialLoadResponseValidation,
} from "../contracts/http";
import type {
  MultiplayerEnvelopeValidation,
  RoomJoinValidation,
  SelfPlayAdvanceBoundaryValidation,
} from "../contracts/validation";
import type {
  AiDifficultyTier,
  AiMoveAnalysis,
  ChessColor,
  ChessMove,
  ConfirmedAiMoveAnalysis,
  EvaluationComponentsCp,
  GameSnapshotStatus,
  PromotionPiece,
  RoomParticipantToken,
  ScoredMoveAlternative,
  SixCharacterRoomCode,
} from "../types/domain";
import type {
  BrowserGameClientRuntimeProjection,
  BrowserSocketState,
  ConfirmedGameClientProjection,
  FrontendClientRuntimeConfiguration,
  InitialLoadRequestRuntimeState,
  MultiplayerClientRoomProjection,
  RoomRestorationState,
} from "../types/clientRuntime";
import type {
  DashboardTemplateGetMessage,
  DashboardTemplateResponseMessage,
  GameSnapshotTransportPayload,
  GameWebSocketClientMessage,
  GameWebSocketServerMessage,
  MultiplayerRestoreFailureCode,
  MultiplayerWebSocketClientMessage,
  MultiplayerWebSocketServerMessage,
  WebSocket_game,
  WebSocket_multiplayer,
  WebSocket_observability,
} from "../contracts/websocket";
import { createStore } from "zustand/vanilla";

const INITIAL_LOAD_PATH: GET_api_initial_load["path"] = "/api/initial-load";
const HTTP_JSON_MEDIA_TYPE: HttpJsonSerialization = "application/json";
const GAME_SOCKET_PATH: WebSocket_game["path"] = "/ws/game";
const MULTIPLAYER_SOCKET_PATH: WebSocket_multiplayer["path"] =
  "/ws/multiplayer";
const OBSERVABILITY_SOCKET_PATH: WebSocket_observability["path"] =
  "/ws/observability";

type InitialLoadOutcome = Exclude<
  InitialLoadRequestRuntimeState,
  { state: "pending" }
>;

type PendingRoomOperation = "create" | "join";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requireRecord(value: unknown, name: string): Record<string, unknown> {
  if (!isRecord(value)) {
    throw new TypeError(`${name} must be a JSON object.`);
  }

  return value;
}

function requireString(value: unknown, name: string): string {
  if (typeof value !== "string") {
    throw new TypeError(`${name} must be a string.`);
  }

  return value;
}

function requireInteger(value: unknown, name: string): number {
  if (typeof value !== "number" || !Number.isInteger(value)) {
    throw new TypeError(`${name} must be an integer.`);
  }

  return value;
}

function isPromotionPiece(value: unknown): value is PromotionPiece {
  return value === "q" || value === "r" || value === "b" || value === "n";
}

function parseChessMove(value: unknown): ChessMove {
  const move = requireRecord(value, "Chess move");
  const fromSquare = requireString(move.fromSquare, "fromSquare");
  const toSquare = requireString(move.toSquare, "toSquare");

  if ("promotion" in move) {
    if (!isPromotionPiece(move.promotion)) {
      throw new TypeError("promotion must be a permitted promotion piece.");
    }

    return { fromSquare, toSquare, promotion: move.promotion };
  }

  return { fromSquare, toSquare };
}

function parseGameStatus(value: unknown): GameSnapshotStatus {
  const status = requireRecord(value, "Game status");
  const kind = requireString(status.kind, "Game status kind");

  switch (kind) {
    case "active":
      return { kind };
    case "checkmate":
      return { kind };
    case "stalemate":
      return { kind };
    case "draw":
      return { kind };
    case "resignation":
      return { kind };
    case "disconnect_forfeit": {
      const winnerColor = status.winnerColor;

      if (winnerColor !== "white" && winnerColor !== "black") {
        throw new TypeError(
          "A disconnect-forfeit status requires a valid winnerColor.",
        );
      }

      return { kind, winnerColor };
    }
    default:
      throw new TypeError(`Unsupported game status kind: ${kind}`);
  }
}

function parseGameSnapshot(value: unknown): GameSnapshotTransportPayload {
  const snapshot = requireRecord(value, "Game snapshot");
  const sessionId = requireString(snapshot.session_id, "session_id");
  const ply = requireInteger(snapshot.ply, "ply");

  if (ply < 0) {
    throw new TypeError("ply must not be negative.");
  }

  const fen = requireString(snapshot.fen, "fen");
  const rawHistory = snapshot.san_history;

  if (!Array.isArray(rawHistory)) {
    throw new TypeError("san_history must be an array.");
  }

  const sanHistory = rawHistory.map((san, index) =>
    requireString(san, `san_history[${index}]`),
  );
  const rawLastMove = snapshot.last_move;
  const lastMove = rawLastMove === null ? null : parseChessMove(rawLastMove);
  const sideToMove = snapshot.side_to_move;

  if (sideToMove !== "white" && sideToMove !== "black") {
    throw new TypeError("side_to_move must be white or black.");
  }

  return {
    session_id: sessionId,
    ply,
    fen,
    san_history: sanHistory,
    last_move: lastMove,
    side_to_move: sideToMove as ChessColor,
    status: parseGameStatus(snapshot.status),
  };
}

function parseEvaluation(value: unknown): EvaluationComponentsCp {
  const evaluation = requireRecord(value, "Analysis evaluation");
  const fields = [
    "materialCp",
    "pieceSquareCp",
    "pawnStructureCp",
    "kingSafetyCp",
    "mobilityCp",
    "totalCp",
  ] as const;

  const parsed: Record<(typeof fields)[number], number> = {
    materialCp: 0,
    pieceSquareCp: 0,
    pawnStructureCp: 0,
    kingSafetyCp: 0,
    mobilityCp: 0,
    totalCp: 0,
  };

  for (const field of fields) {
    const component = evaluation[field];

    if (typeof component !== "number" || !Number.isFinite(component)) {
      throw new TypeError(`${field} must be a finite number.`);
    }

    parsed[field] = component;
  }

  return parsed;
}

function parseAiMoveAnalysis(value: unknown): AiMoveAnalysis {
  const analysis = requireRecord(value, "AI move analysis");
  const why = requireString(analysis.why, "analysis.why");
  const evaluation = parseEvaluation(analysis.evaluation);
  const rawAlternatives = analysis.alternatives;

  if (!Array.isArray(rawAlternatives)) {
    throw new TypeError("analysis.alternatives must be an array.");
  }

  const alternatives: ScoredMoveAlternative[] = rawAlternatives.map(
    (rawAlternative, index) => {
      const alternative = requireRecord(
        rawAlternative,
        `analysis.alternatives[${index}]`,
      );
      const scoreCp = alternative.scoreCp;

      if (typeof scoreCp !== "number" || !Number.isFinite(scoreCp)) {
        throw new TypeError(
          `analysis.alternatives[${index}].scoreCp must be a finite number.`,
        );
      }

      return {
        move: parseChessMove(alternative.move),
        scoreCp,
      };
    },
  );

  return { why, evaluation, alternatives };
}

function parseGameServerMessage(value: unknown): GameWebSocketServerMessage {
  const message = requireRecord(value, "Game WebSocket message");
  const type = requireString(message.type, "Game message type");

  switch (type) {
    case "started":
      return { type, snapshot: parseGameSnapshot(message.snapshot) };
    case "start_failed":
      return { type, code: requireString(message.code, "start_failed.code") };
    case "snapshot":
      return { type, snapshot: parseGameSnapshot(message.snapshot) };
    case "move_rejected":
      return { type };
    case "analysis": {
      const sessionId = requireString(message.sessionId, "analysis.sessionId");
      const ply = requireInteger(message.ply, "analysis.ply");

      if (ply < 0) {
        throw new TypeError("analysis.ply must not be negative.");
      }

      const confirmedAnalysis: ConfirmedAiMoveAnalysis = {
        sessionId,
        ply,
        analysis: parseAiMoveAnalysis(message.analysis),
      };

      return { type, ...confirmedAnalysis };
    }
    default:
      throw new TypeError(`Unsupported game message type: ${type}`);
  }
}

function parseRestoreFailureCode(
  value: unknown,
): MultiplayerRestoreFailureCode {
  switch (value) {
    case "invalid_token":
    case "room_unavailable":
    case "room_mismatch":
    case "restore_expired":
    case "read_denied":
      return value;
    default:
      throw new TypeError("Unsupported multiplayer restoration failure code.");
  }
}

function parseMultiplayerServerMessage(
  value: unknown,
): MultiplayerWebSocketServerMessage {
  const message = requireRecord(value, "Multiplayer WebSocket message");
  const version = message.v;
  const type = requireString(message.type, "Multiplayer message type");

  if (version !== 1) {
    throw new TypeError("Multiplayer message version must be 1.");
  }

  const envelope: MultiplayerEnvelopeValidation = {
    v: 1,
    type:
      type === "room.create" ||
      type === "room.join" ||
      type === "room.move" ||
      type === "room.resume"
        ? type
        : "room.create",
  };

  void envelope;

  switch (type) {
    case "room.created": {
      const roomCode = requireString(message.room_code, "room_code");

      if (roomCode.length !== 6) {
        throw new TypeError("A created room code must contain six characters.");
      }

      return {
        v: 1,
        type,
        room_id: requireString(message.room_id, "room_id"),
        room_code: roomCode,
        participant_token: requireString(
          message.participant_token,
          "participant_token",
        ),
      };
    }
    case "room.joined":
      return {
        v: 1,
        type,
        room_id: requireString(message.room_id, "room_id"),
        participant_token: requireString(
          message.participant_token,
          "participant_token",
        ),
      };
    case "room.operation_failed":
      return { v: 1, type };
    case "room.snapshot":
      return {
        v: 1,
        type,
        room_id: requireString(message.room_id, "room_id"),
        snapshot: parseGameSnapshot(message.snapshot),
      };
    case "room.move_rejected":
      return { v: 1, type };
    case "room.restore_failed":
      return {
        v: 1,
        type,
        room_id: requireString(message.room_id, "room_id"),
        code: parseRestoreFailureCode(message.code),
      };
    default:
      throw new TypeError(`Unsupported multiplayer message type: ${type}`);
  }
}

function parseDashboardTemplateResponse(
  value: unknown,
): DashboardTemplateResponseMessage {
  const message = requireRecord(value, "Observability WebSocket message");
  const type = requireString(message.type, "Observability message type");
  const requestId = requireString(message.request_id, "request_id");

  if (type === "dashboard_template.result") {
    return {
      type,
      request_id: requestId,
      content: requireString(message.content, "content"),
    };
  }

  if (type === "dashboard_template.failure") {
    return {
      type,
      request_id: requestId,
      code: requireString(message.code, "code"),
    };
  }

  throw new TypeError(`Unsupported observability message type: ${type}`);
}

function createInitialProjection(): BrowserGameClientRuntimeProjection {
  return {
    confirmedGame: null,
    latestAnalysis: null,
    gameConnectionState: "pending",
    multiplayerConnectionState: "pending",
    multiplayerRoom: null,
    startupPending: false,
    humanMoveInFlight: false,
    resignationPending: false,
  };
}

export class BrowserClientRuntime {
  private readonly configuration: FrontendClientRuntimeConfiguration;
  private readonly projectionStore = createStore<BrowserGameClientRuntimeProjection>(
    () => createInitialProjection(),
  );
  private readonly subscribers = new Set<() => void>();

  private gameSocket: WebSocket | null = null;
  private multiplayerSocket: WebSocket | null = null;
  private observabilitySocket: WebSocket | null = null;
  private observabilitySocketState: BrowserSocketState = "pending";

  private initialLoadState: InitialLoadRequestRuntimeState = {
    state: "pending",
  };
  private initialLoadRequestGeneration = 0;
  private initialLoadInterface: IInitialLoadInterface | null = null;
  private onlineLobby: IOnlineLobby | null = null;
  private observabilityReviewPanel: IObservabilityReviewPanel | null = null;

  private startupFailureCode: string | null = null;
  private pendingRoomOperation: PendingRoomOperation | null = null;
  private observabilityRequestId: string | null = null;
  private multiplayerNeedsRestore = false;
  private latestMultiplayerMessage: MultiplayerWebSocketServerMessage | null =
    null;

  private gameMoveRejected = false;
  private roomMoveRejected = false;
  private roomRestorationFailureCode: MultiplayerRestoreFailureCode | null =
    null;

  constructor(
    configuration: FrontendClientRuntimeConfiguration =
      SharedRuntimeConfig_A.loadFrontendValues(),
  ) {
    this.configuration = configuration;
    this.projectionStore.subscribe(() => this.emit());
  }

  subscribe = (listener: () => void): (() => void) => {
    this.subscribers.add(listener);
    return () => {
      this.subscribers.delete(listener);
    };
  };

  getProjection = (): BrowserGameClientRuntimeProjection =>
    this.projectionStore.getState();

  getInitialLoadState = (): InitialLoadRequestRuntimeState =>
    this.initialLoadState;

  getStartupFailureCode = (): string | null => this.startupFailureCode;

  getObservabilitySocketState = (): BrowserSocketState =>
    this.observabilitySocketState;

  getGameMoveRejected = (): boolean => this.gameMoveRejected;

  getRoomMoveRejected = (): boolean => this.roomMoveRejected;

  getRoomRestorationFailureCode =
    (): MultiplayerRestoreFailureCode | null =>
      this.roomRestorationFailureCode;

  getLatestMultiplayerMessage =
    (): MultiplayerWebSocketServerMessage | null =>
      this.latestMultiplayerMessage;

  getGameOperationFeedback = (): "move_rejected" | null =>
    this.gameMoveRejected || this.roomMoveRejected ? "move_rejected" : null;

  private emit(): void {
    for (const listener of this.subscribers) {
      listener();
    }
  }

  private setObservabilitySocketState(state: BrowserSocketState): void {
    if (this.observabilitySocketState === state) {
      return;
    }

    this.observabilitySocketState = state;
    this.emit();
  }

  private setProjection(
    projection: BrowserGameClientRuntimeProjection,
  ): void {
    this.projectionStore.setState(projection, true);
  }

  private webSocketUrl(
    path:
      | WebSocket_game["path"]
      | WebSocket_multiplayer["path"]
      | WebSocket_observability["path"],
  ): string {
    if (
      this.configuration.viteBackendProxyPort !==
      this.configuration.backendPort
    ) {
      throw new TypeError(
        "VITE_BACKEND_PROXY_PORT must match BACKEND_PORT before opening a WebSocket.",
      );
    }

    const base = import.meta.env.DEV
      ? new URL(`ws://localhost:${this.configuration.frontendPort}`)
      : new URL(this.configuration.frontendWsApiBase);

    if (base.protocol !== "ws:" && base.protocol !== "wss:") {
      throw new TypeError(
        "FRONTEND_WS_API_BASE must use the ws: or wss: protocol.",
      );
    }

    return new URL(path, base).toString();
  }

  private sendFrame(socket: WebSocket, message: object): void {
    if (socket.readyState !== WebSocket.OPEN) {
      throw new Error("The WebSocket is not open.");
    }

    socket.send(JSON.stringify(message));
  }

  registerInitialLoadInterface(
    receiver: IInitialLoadInterface,
  ): () => void {
    this.initialLoadInterface = receiver;

    return () => {
      if (this.initialLoadInterface === receiver) {
        this.initialLoadInterface = null;
      }
    };
  }

  registerOnlineLobby(lobby: IOnlineLobby): () => void {
    this.onlineLobby = lobby;
    lobby.enableRoomActions(
      this.projectionStore.getState().multiplayerConnectionState === "ready",
    );

    return () => {
      if (this.onlineLobby === lobby) {
        this.onlineLobby = null;
      }
    };
  }

  registerObservabilityReviewPanel(
    panel: IObservabilityReviewPanel,
  ): () => void {
    this.observabilityReviewPanel = panel;

    return () => {
      if (this.observabilityReviewPanel === panel) {
        this.observabilityReviewPanel = null;
      }
    };
  }

  // 
  async requestInitialLoad(): Promise<void> {
    const requestGeneration = ++this.initialLoadRequestGeneration;
    const completeRequest = (outcome: InitialLoadOutcome): void => {
      if (requestGeneration === this.initialLoadRequestGeneration) {
        this.handleInitialLoadResult(outcome);
      }
    };

    this.initialLoadState = { state: "pending" };
    this.emit();

    let requestId: string;

    try {
      requestId = crypto.randomUUID();
    } catch {
      completeRequest({ state: "transport_failed" });
      return;
    }

    const requestHeader: CorrelationHeaderValidation["requestHeader"] = {
      "X-Request-ID": requestId,
    };
    let response: Response;

    try {
      response = await fetch(INITIAL_LOAD_PATH, {
        method: "GET",
        headers: {
          ...requestHeader,
          Accept: HTTP_JSON_MEDIA_TYPE,
        },
      });
    } catch {
      completeRequest({ state: "transport_failed" });
      return;
    }

    let outcome: InitialLoadOutcome;

    try {
      const responseRequestId = response.headers.get("X-Request-ID");

      if (responseRequestId === null || responseRequestId !== requestId) {
        throw new TypeError(
          "The initial-load response correlation ID is missing or mismatched.",
        );
      }

      const responseHeader: CorrelationHeaderValidation["responseHeader"] = {
        "X-Request-ID": responseRequestId,
      };
      const correlationHeaders: CorrelationHeaderValidation = {
        requestHeader,
        responseHeader,
      };
      void correlationHeaders;

      if (response.status !== 200) {
        outcome = {
          state: "http_failed",
          statusCode: response.status,
        };
      } else {
        const body: unknown = await response.json();

        if (!isRecord(body) || body.status !== "ready") {
          throw new TypeError("The initial-load response body is invalid.");
        }

        const validatedResponse: InitialLoadResponseValidation = {
          statusCode: 200,
          body: { status: "ready" },
        };
        void validatedResponse;

        outcome = {
          state: "succeeded",
          response: { status: "ready" },
        };
      }
    } catch {
      // Invalid response and correlation data cannot establish readiness. Keep
      // the existing retryable degraded state instead of leaving the request pending.
      outcome = { state: "transport_failed" };
    }

    completeRequest(outcome);
  }

  handleInitialLoadResult(outcome: InitialLoadOutcome): void {
    this.initialLoadState = outcome;
    this.emit();
    this.initialLoadInterface?.receiveInitialLoadResult(outcome);
  }

  // 
  openGameSocket(): void {
    // An explicit open request follows a new startup attempt, including when
    // the existing socket is already ready.
    this.startupFailureCode = null;

    if (
      this.gameSocket !== null &&
      this.gameSocket.readyState !== WebSocket.CLOSED
    ) {
      return;
    }

    let socket: WebSocket;

    try {
      socket = new WebSocket(this.webSocketUrl(GAME_SOCKET_PATH));
    } catch {
      this.startupFailureCode = "Game connection unavailable.";
      const current = this.projectionStore.getState();
      this.setProjection({
        ...current,
        gameConnectionState: "unavailable",
        startupPending: false,
      });
      return;
    }

    this.gameSocket = socket;

    const projection = this.projectionStore.getState();
    this.setProjection({
      ...projection,
      gameConnectionState: "pending",
    });

    socket.addEventListener("open", () => {
      if (this.gameSocket !== socket) {
        return;
      }

      const current = this.projectionStore.getState();
      this.setProjection({
        ...current,
        gameConnectionState: "ready",
      });
    });

    socket.addEventListener("message", (event) => {
      if (this.gameSocket === socket) {
        this.handleGameSocketMessage(event);
      }
    });

    socket.addEventListener("error", () => {
      if (this.gameSocket === socket) {
        this.handleGameSocketError();
      }
    });

    socket.addEventListener("close", () => {
      if (this.gameSocket === socket) {
        this.handleGameSocketClose();
      }
    });
  }

  closeGameSocket(): void {
    const socket = this.gameSocket;
    this.gameSocket = null;

    if (socket !== null && socket.readyState !== WebSocket.CLOSED) {
      socket.close();
    }

    const current = this.projectionStore.getState();

    if (current.startupPending) {
      this.startupFailureCode = "Game connection closed.";
    }

    this.setProjection({
      ...current,
      gameConnectionState: "unavailable",
      startupPending: false,
      humanMoveInFlight: false,
      resignationPending: false,
    });
  }

  handleGameSocketError(): void {
    const current = this.projectionStore.getState();
    this.startupFailureCode = "Game connection unavailable.";

    this.setProjection({
      ...current,
      gameConnectionState: "unavailable",
      startupPending: false,
      humanMoveInFlight: false,
      resignationPending: false,
    });
  }

  handleGameSocketClose(): void {
    this.gameSocket = null;
    const current = this.projectionStore.getState();

    if (current.startupPending) {
      this.startupFailureCode = "Game connection closed.";
    }

    this.setProjection({
      ...current,
      gameConnectionState: "unavailable",
      startupPending: false,
      humanMoveInFlight: false,
      resignationPending: false,
    });
  }

  start_game(tier: AiDifficultyTier): void {
    const socket = this.gameSocket;

    if (
      socket === null ||
      socket.readyState !== WebSocket.OPEN ||
      this.projectionStore.getState().startupPending
    ) {
      throw new Error("The game WebSocket is not ready to start a game.");
    }

    const message: GameWebSocketClientMessage = { type: "start", tier };
    this.sendFrame(socket, message);

    const current = this.projectionStore.getState();
    this.startupFailureCode = null;
    this.setProjection({
      ...current,
      startupPending: true,
      humanMoveInFlight: false,
      resignationPending: false,
    });
  }

  // 
  resetGameForNewGame(): void {
    const current = this.projectionStore.getState();
    const game = current.confirmedGame;

    if (
      game === null ||
      game.status.kind === "active" ||
      current.gameConnectionState !== "ready"
    ) {
      return;
    }

    this.startupFailureCode = null;
    this.gameMoveRejected = false;
    this.setProjection({
      ...current,
      confirmedGame: null,
      latestAnalysis: null,
      startupPending: false,
      humanMoveInFlight: false,
      resignationPending: false,
    });
  }

  reconcile_game_start_response(message: GameWebSocketServerMessage): void {
    if (message.type === "started") {
      this.applyConfirmedGameSnapshot(message.snapshot);
      this.startupFailureCode = null;
      const current = this.projectionStore.getState();

      this.setProjection({
        ...current,
        confirmedGame: this.mapConfirmedGame(message.snapshot),
        latestAnalysis: null,
        gameConnectionState: "ready",
        startupPending: false,
        humanMoveInFlight: false,
        resignationPending: false,
      });
      return;
    }

    if (message.type === "start_failed") {
      this.startupFailureCode = message.code;
      const current = this.projectionStore.getState();

      this.setProjection({
        ...current,
        startupPending: false,
        humanMoveInFlight: false,
      });
      return;
    }

    throw new TypeError(
      "Game startup reconciliation accepts only started or start_failed messages.",
    );
  }

  private mapConfirmedGame(
    snapshot: GameSnapshotTransportPayload,
  ): ConfirmedGameClientProjection {
    return {
      sessionId: snapshot.session_id,
      ply: snapshot.ply,
      fen: snapshot.fen,
      sanHistory: snapshot.san_history,
      lastMove: snapshot.last_move,
      sideToMove: snapshot.side_to_move,
      status: snapshot.status,
    };
  }

  // 
  handleGameSocketMessage(event: MessageEvent<string>): void {
    this.handleGameMessage(event);
  }

  handleGameMessage(event: MessageEvent<string>): void {
    const message = parseGameServerMessage(JSON.parse(event.data));

    if (message.type === "started" || message.type === "start_failed") {
      this.reconcile_game_start_response(message);
      return;
    }

    this.decodeAndDispatchGameMessage(message);
  }

  decodeAndDispatchGameMessage(message: GameWebSocketServerMessage): void {
    if (message.type === "snapshot") {
      this.applyConfirmedGameSnapshot(message.snapshot);
      return;
    }

    if (message.type === "move_rejected") {
      this.applyGameMoveRejection();
      return;
    }

    if (message.type === "analysis") {
      this.handleAnalysisMessage(message);
    }
  }

  handleAnalysisMessage(
    message: Extract<GameWebSocketServerMessage, { type: "analysis" }>,
  ): void {
    const analysis: ConfirmedAiMoveAnalysis = {
      sessionId: message.sessionId,
      ply: message.ply,
      analysis: message.analysis,
    };
    const current = this.projectionStore.getState();

    this.setProjection({
      ...current,
      latestAnalysis: analysis,
    });
  }

  // 
  applyConfirmedGameSnapshot(snapshot: GameSnapshotTransportPayload): void {
    const confirmedSnapshot = parseGameSnapshot(snapshot);
    const confirmedGame = this.mapConfirmedGame(confirmedSnapshot);
    const current = this.projectionStore.getState();

    this.gameMoveRejected = false;
    this.setProjection({
      ...current,
      confirmedGame,
      gameConnectionState: "ready",
      humanMoveInFlight: false,
      resignationPending:
        confirmedSnapshot.status.kind === "active"
          ? current.resignationPending
          : false,
    });
  }

  private applyGameMoveRejection(): void {
    const current = this.projectionStore.getState();

    if (!current.humanMoveInFlight) {
      return;
    }

    this.gameMoveRejected = true;
    this.setProjection({
      ...current,
      humanMoveInFlight: false,
    });
  }

  // 
  requestHumanMove(move: ChessMove): void {
    const current = this.projectionStore.getState();
    const game = current.confirmedGame;
    const socket = this.gameSocket;

    if (
      socket === null ||
      socket.readyState !== WebSocket.OPEN ||
      game === null ||
      game.status.kind !== "active" ||
      current.humanMoveInFlight ||
      current.startupPending
    ) {
      return;
    }

    const message: GameWebSocketClientMessage =
      move.promotion === undefined
        ? {
            type: "move",
            session_id: game.sessionId,
            from_square: move.fromSquare,
            to_square: move.toSquare,
          }
        : {
            type: "move",
            session_id: game.sessionId,
            from_square: move.fromSquare,
            to_square: move.toSquare,
            promotion: move.promotion,
          };

    this.sendFrame(socket, message);
    this.gameMoveRejected = false;
    this.setProjection({
      ...current,
      humanMoveInFlight: true,
    });
  }

  submitMove(move: ChessMove): void {
    this.requestHumanMove(move);
  }

  send_game_move(move: ChessMove): void {
    this.requestHumanMove(move);
  }

  // 
  requestResignation(): void {
    const current = this.projectionStore.getState();
    const game = current.confirmedGame;
    const socket = this.gameSocket;

    if (
      socket === null ||
      socket.readyState !== WebSocket.OPEN ||
      game === null ||
      game.status.kind !== "active" ||
      current.humanMoveInFlight ||
      current.resignationPending ||
      current.startupPending
    ) {
      return;
    }

    const message: GameWebSocketClientMessage = { type: "resign" };
    this.sendFrame(socket, message);
    this.setProjection({
      ...current,
      resignationPending: true,
    });
  }

  // 
  openMultiplayerSocket(): void {
    if (
      this.multiplayerSocket !== null &&
      this.multiplayerSocket.readyState !== WebSocket.CLOSED
    ) {
      return;
    }

    let socket: WebSocket;

    try {
      socket = new WebSocket(this.webSocketUrl(MULTIPLAYER_SOCKET_PATH));
    } catch {
      this.handleMultiplayerSocketError();
      return;
    }

    this.multiplayerSocket = socket;

    const current = this.projectionStore.getState();
    this.setProjection({
      ...current,
      multiplayerConnectionState: "pending",
    });
    this.onlineLobby?.enableRoomActions(false);

    socket.addEventListener("open", () => {
      if (this.multiplayerSocket === socket) {
        this.handleMultiplayerSocketOpen();
      }
    });

    socket.addEventListener("message", (event) => {
      if (this.multiplayerSocket === socket) {
        this.handleMultiplayerMessage(event);
      }
    });

    socket.addEventListener("error", () => {
      if (this.multiplayerSocket === socket) {
        this.handleMultiplayerSocketError();
      }
    });

    socket.addEventListener("close", () => {
      if (this.multiplayerSocket === socket) {
        this.handleMultiplayerSocketClose();
      }
    });
  }

  handleMultiplayerSocketOpen(): void {
    const current = this.projectionStore.getState();
    this.setProjection({
      ...current,
      multiplayerConnectionState: "ready",
    });
    this.onlineLobby?.enableRoomActions(true);

    const room = this.projectionStore.getState().multiplayerRoom;

    if (this.multiplayerNeedsRestore && room !== null) {
      this.multiplayerNeedsRestore = false;
      this.sendRoomResume(room.roomId, room.participantToken);
    }
  }

  handleMultiplayerSocketError(): void {
    const socket = this.multiplayerSocket;
    this.multiplayerSocket = null;
    const current = this.projectionStore.getState();
    const room = current.multiplayerRoom;
    this.multiplayerNeedsRestore = room !== null;
    this.pendingRoomOperation = null;

    this.setProjection({
      ...current,
      multiplayerConnectionState: "unavailable",
      multiplayerRoom:
        room === null
          ? null
          : { ...room, restorationState: "pending" },
      humanMoveInFlight: false,
    });
    this.onlineLobby?.enableRoomActions(false);

    if (socket !== null && socket.readyState !== WebSocket.CLOSED) {
      socket.close();
    }
  }

  handleMultiplayerSocketClose(): void {
    this.multiplayerSocket = null;
    const current = this.projectionStore.getState();
    const room = current.multiplayerRoom;
    this.multiplayerNeedsRestore = room !== null;
    this.pendingRoomOperation = null;

    this.setProjection({
      ...current,
      multiplayerConnectionState: "unavailable",
      multiplayerRoom:
        room === null
          ? null
          : { ...room, restorationState: "pending" },
      humanMoveInFlight: false,
    });
    this.onlineLobby?.enableRoomActions(false);
  }

  // 
  handleMultiplayerMessage(event: MessageEvent<string>): void {
    this.decodeAndDispatchMultiplayerMessage(event);
  }

  decodeAndDispatchMultiplayerMessage(
    event: MessageEvent<string>,
  ): void {
    const message = parseMultiplayerServerMessage(JSON.parse(event.data));
    this.latestMultiplayerMessage = message;

    switch (message.type) {
      case "room.created":
      case "room.joined":
      case "room.operation_failed":
        this.handleRoomOperationResult(message);
        break;
      case "room.snapshot":
        if (message.snapshot.status.kind === "disconnect_forfeit") {
          this.applyDisconnectForfeitSnapshot(message);
          break;
        }

        this.applyRoomSnapshot(message);
        break;
      case "room.move_rejected":
        this.applyRoomMoveRejection();
        break;
      case "room.restore_failed":
        this.applyRestoreFailure(message);
        break;
    }

    this.emit();
  }

  handleRoomOperationResult(message: MultiplayerWebSocketServerMessage): void {
    if (message.type === "room.created") {
      this.applyRoomCreationResult(message);
      return;
    }

    if (
      message.type === "room.joined" ||
      message.type === "room.operation_failed"
    ) {
      this.applyRoomAdmissionResult(message);
    }
  }

  private applyRoomCreationResult(
    message: Extract<
      MultiplayerWebSocketServerMessage,
      { type: "room.created" }
    >,
  ): void {
    if (this.pendingRoomOperation !== "create") {
      return;
    }

    this.pendingRoomOperation = null;
    this.roomMoveRejected = false;
    this.roomRestorationFailureCode = null;

    const room: MultiplayerClientRoomProjection = {
      roomId: message.room_id,
      participantToken: message.participant_token as RoomParticipantToken,
      restorationState: "pending",
    };
    const current = this.projectionStore.getState();

    this.setProjection({
      ...current,
      multiplayerRoom: room,
    });
    this.onlineLobby?.handleRoomCreationResult(message);
  }

  applyRoomAdmissionResult(
    message: Extract<
      MultiplayerWebSocketServerMessage,
      { type: "room.joined" | "room.operation_failed" }
    >,
  ): void {
    if (message.type === "room.joined") {
      if (this.pendingRoomOperation !== "join") {
        return;
      }

      this.pendingRoomOperation = null;
      this.roomMoveRejected = false;
      this.roomRestorationFailureCode = null;

      const room: MultiplayerClientRoomProjection = {
        roomId: message.room_id,
        participantToken: message.participant_token as RoomParticipantToken,
        restorationState: "pending",
      };
      const current = this.projectionStore.getState();

      this.setProjection({
        ...current,
        multiplayerRoom: room,
      });
      this.onlineLobby?.handleRoomAdmissionResult(message);
      return;
    }

    const failedOperation = this.pendingRoomOperation;
    this.pendingRoomOperation = null;

    if (failedOperation === "create") {
      this.onlineLobby?.handleRoomCreationResult(message);
    } else if (failedOperation === "join") {
      this.onlineLobby?.handleRoomAdmissionResult(message);
    }

    this.emit();
  }

  // 
  applyRoomSnapshot(
    message: Extract<
      MultiplayerWebSocketServerMessage,
      { type: "room.snapshot" }
    >,
  ): void {
    const current = this.projectionStore.getState();
    const room = current.multiplayerRoom;

    if (room === null || message.room_id !== room.roomId) {
      return;
    }

    const snapshot = parseGameSnapshot(message.snapshot);
    const confirmedGame = this.mapConfirmedGame(snapshot);
    const restoredRoom: MultiplayerClientRoomProjection = {
      ...room,
      restorationState: "restored",
    };

    this.multiplayerNeedsRestore = false;
    this.roomMoveRejected = false;
    this.roomRestorationFailureCode = null;
    this.setProjection({
      ...current,
      confirmedGame,
      multiplayerRoom: restoredRoom,
      humanMoveInFlight: false,
      resignationPending: false,
    });
  }

  // 
  applyDisconnectForfeitSnapshot(
    message: Extract<
      MultiplayerWebSocketServerMessage,
      { type: "room.snapshot" }
    >,
  ): void {
    const snapshot = parseGameSnapshot(message.snapshot);

    if (snapshot.status.kind !== "disconnect_forfeit") {
      throw new TypeError(
        "A disconnect-forfeit snapshot must contain a disconnect_forfeit status.",
      );
    }

    this.applyRoomSnapshot({
      ...message,
      snapshot,
    });
  }

  // 
  applyRoomMoveRejection(): void {
    const current = this.projectionStore.getState();

    if (!current.humanMoveInFlight) {
      return;
    }

    this.roomMoveRejected = true;
    this.setProjection({
      ...current,
      humanMoveInFlight: false,
    });
  }

  // 
  applyRestoreFailure(
    message: Extract<
      MultiplayerWebSocketServerMessage,
      { type: "room.restore_failed" }
    >,
  ): void {
    const current = this.projectionStore.getState();
    const room = current.multiplayerRoom;

    if (
      room === null ||
      message.room_id !== room.roomId ||
      room.restorationState !== "pending"
    ) {
      return;
    }

    this.multiplayerNeedsRestore = false;
    this.roomRestorationFailureCode = message.code;

    const restorationState: RoomRestorationState = "failed";
    this.setProjection({
      ...current,
      multiplayerRoom: {
        ...room,
        restorationState,
      },
      humanMoveInFlight: false,
    });
  }

  sendRoomCreate(): void {
    const socket = this.multiplayerSocket;

    if (
      socket === null ||
      socket.readyState !== WebSocket.OPEN ||
      this.pendingRoomOperation !== null
    ) {
      return;
    }

    const message: MultiplayerWebSocketClientMessage = {
      v: 1,
      type: "room.create",
    };
    this.sendFrame(socket, message);
    this.pendingRoomOperation = "create";
    this.emit();
  }

  sendRoomJoin(code: SixCharacterRoomCode): void {
    const validation: RoomJoinValidation = {
      room_code: code,
      requiredLength: 6,
      characterSet: "unrestricted",
    };

    if (validation.room_code.length !== validation.requiredLength) {
      throw new TypeError("A room code must contain exactly six characters.");
    }

    const socket = this.multiplayerSocket;

    if (
      socket === null ||
      socket.readyState !== WebSocket.OPEN ||
      this.pendingRoomOperation !== null
    ) {
      return;
    }

    const message: MultiplayerWebSocketClientMessage = {
      v: 1,
      type: "room.join",
      room_code: validation.room_code,
    };
    this.sendFrame(socket, message);
    this.pendingRoomOperation = "join";
    this.emit();
  }

  // 
  sendRoomResume(
    roomId: string,
    participantToken: RoomParticipantToken,
  ): void {
    const room = this.projectionStore.getState().multiplayerRoom;

    if (
      room === null ||
      room.roomId !== roomId ||
      room.participantToken !== participantToken
    ) {
      throw new TypeError(
        "Room restoration must use the active room and its participant token.",
      );
    }

    const socket = this.multiplayerSocket;

    if (socket === null || socket.readyState !== WebSocket.OPEN) {
      throw new Error("The multiplayer WebSocket is not open.");
    }

    const message: MultiplayerWebSocketClientMessage = {
      v: 1,
      type: "room.resume",
      room_id: roomId,
      participant_token: participantToken,
    };
    this.sendFrame(socket, message);

    this.roomRestorationFailureCode = null;
    this.multiplayerNeedsRestore = false;
    const current = this.projectionStore.getState();

    this.setProjection({
      ...current,
      multiplayerRoom: {
        ...room,
        restorationState: "pending",
      },
    });
  }

  // 
  submitRoomMove(move: ChessMove): boolean {
    const current = this.projectionStore.getState();
    const room = current.multiplayerRoom;
    const game = current.confirmedGame;
    const socket = this.multiplayerSocket;

    if (
      socket === null ||
      socket.readyState !== WebSocket.OPEN ||
      room === null ||
      room.restorationState !== "restored" ||
      game === null ||
      game.status.kind !== "active" ||
      current.multiplayerConnectionState !== "ready" ||
      current.humanMoveInFlight
    ) {
      return false;
    }

    const message: MultiplayerWebSocketClientMessage =
      move.promotion === undefined
        ? {
            v: 1,
            type: "room.move",
            from_square: move.fromSquare,
            to_square: move.toSquare,
          }
        : {
            v: 1,
            type: "room.move",
            from_square: move.fromSquare,
            to_square: move.toSquare,
            promotion: move.promotion,
          };

    this.sendFrame(socket, message);
    this.roomMoveRejected = false;
    this.setProjection({
      ...current,
      humanMoveInFlight: true,
    });
    return true;
  }

  // 
  advanceSelfPlay(sessionId: string, confirmedPly: number): void {
    const validation: SelfPlayAdvanceBoundaryValidation = {
      type: "self_play.advance",
      session_id: sessionId,
      confirmed_ply: confirmedPly,
    };

    if (
      validation.session_id.length === 0 ||
      !Number.isInteger(validation.confirmed_ply) ||
      validation.confirmed_ply < 0
    ) {
      throw new TypeError("The self-play advancement request is invalid.");
    }

    const socket = this.gameSocket;

    if (socket === null || socket.readyState !== WebSocket.OPEN) {
      throw new Error("The game WebSocket is not open.");
    }

    const message: GameWebSocketClientMessage = {
      type: validation.type,
      session_id: validation.session_id,
      confirmed_ply: validation.confirmed_ply,
    };
    this.sendFrame(socket, message);
  }

  openObservabilitySocket(): void {
    if (
      this.observabilitySocket !== null &&
      this.observabilitySocket.readyState !== WebSocket.CLOSED
    ) {
      return;
    }

    const socket = new WebSocket(
      this.webSocketUrl(OBSERVABILITY_SOCKET_PATH),
    );
    this.observabilitySocket = socket;
    this.setObservabilitySocketState("pending");

    socket.addEventListener("open", () => {
      if (this.observabilitySocket === socket) {
        this.setObservabilitySocketState("ready");
      }
    });

    socket.addEventListener("message", (event) => {
      if (this.observabilitySocket === socket) {
        this.decodeAndDispatchObservabilityMessage(event);
      }
    });

    socket.addEventListener("error", () => {
      if (this.observabilitySocket === socket) {
        this.setObservabilitySocketState("unavailable");
      }
    });

    socket.addEventListener("close", () => {
      if (this.observabilitySocket === socket) {
        this.observabilitySocket = null;
        this.setObservabilitySocketState("unavailable");
      }
    });
  }

  // 
  decodeAndDispatchObservabilityMessage(
    event: MessageEvent<string>,
  ): void {
    const message = parseDashboardTemplateResponse(
      JSON.parse(event.data),
    );

    if (message.request_id !== this.observabilityRequestId) {
      return;
    }

    this.observabilityRequestId = null;
    const panel = this.observabilityReviewPanel;

    if (panel === null) {
      return;
    }

    panel.handleTemplateResponse(message);
  }

  // 
  requestDashboardTemplate(requestId: string): void;
  requestDashboardTemplate(message: DashboardTemplateGetMessage): void;
  requestDashboardTemplate(
    request: string | DashboardTemplateGetMessage,
  ): void {
    const message: DashboardTemplateGetMessage =
      typeof request === "string"
        ? {
            type: "dashboard_template.get",
            request_id: request,
          }
        : request;

    if (
      message.type !== "dashboard_template.get" ||
      typeof message.request_id !== "string"
    ) {
      throw new TypeError("The dashboard-template request is invalid.");
    }

    const socket = this.observabilitySocket;

    if (
      socket === null ||
      this.observabilitySocketState !== "ready" ||
      socket.readyState !== WebSocket.OPEN
    ) {
      throw new Error("The observability WebSocket is not open.");
    }

    this.sendFrame(socket, message);
    this.observabilityRequestId = message.request_id;
  }
}

// 
