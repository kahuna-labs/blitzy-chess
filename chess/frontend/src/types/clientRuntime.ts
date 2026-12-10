import type {
  AiDifficultyTier,
  ChessColor,
  ChessMove,
  ConfirmedAiMoveAnalysis,
  GameSnapshotStatus,
} from "./domain";

export interface ConfirmedGameClientProjection {
  sessionId: string;
  ply: number;
  fen: string;
  sanHistory: readonly string[];
  lastMove: ChessMove | null;
  sideToMove: ChessColor;
  status: GameSnapshotStatus;
}

export type BrowserSocketState = "pending" | "ready" | "unavailable";

export type RoomRestorationState = "pending" | "restored" | "failed";

export interface MultiplayerClientRoomProjection {
  roomId: string;
  participantToken: string;
  restorationState: RoomRestorationState;
}

export interface BrowserGameClientRuntimeProjection {
  confirmedGame: ConfirmedGameClientProjection | null;
  latestAnalysis: ConfirmedAiMoveAnalysis | null;
  gameConnectionState: BrowserSocketState;
  multiplayerConnectionState: BrowserSocketState;
  multiplayerRoom: MultiplayerClientRoomProjection | null;
  startupPending: boolean;
  humanMoveInFlight: boolean;
  resignationPending: boolean;
}

export type InitialLoadRequestRuntimeState =
  | { state: "pending" }
  | {
      state: "succeeded";
      response: { status: "ready" };
    }
  | {
      state: "http_failed";
      statusCode: number;
    }
  | {
      state: "transport_failed";
    };

export interface FrontendClientRuntimeConfiguration {
  backendPort: number;
  frontendPort: number;
  viteBackendProxyPort: number;
  frontendWsApiBase: string;
  selfPlayAiTier: AiDifficultyTier;
}
