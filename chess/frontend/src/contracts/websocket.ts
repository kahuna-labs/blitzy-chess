import type {
  ChessColor,
  ChessMove,
  ConfirmedAiMoveAnalysis,
  GameSnapshotStatus,
  PromotionPiece,
} from "../types/domain";
import type { GameWebSocketClientMessage } from "./game_websocket_client_messages";

export type { GameWebSocketClientMessage } from "./game_websocket_client_messages";

export interface WebSocket_observability {
  kind: "WebSocket";
  path: "/ws/observability";
  serialization: "JSON frames";
  clientMessages: DashboardTemplateGetMessage;
  serverMessages: DashboardTemplateResponseMessage;
}

export interface DashboardTemplateGetMessage {
  type: "dashboard_template.get";
  request_id: string;
}

export type MultiplayerRestoreFailureCode =
  | "invalid_token"
  | "room_unavailable"
  | "room_mismatch"
  | "restore_expired"
  | "read_denied";

export type MultiplayerWebSocketServerMessage =
  | {
      v: 1;
      type: "room.created";
      room_id: string;
      room_code: string;
      participant_token: string;
    }
  | {
      v: 1;
      type: "room.joined";
      room_id: string;
      participant_token: string;
    }
  | {
      v: 1;
      type: "room.operation_failed";
    }
  | {
      v: 1;
      type: "room.snapshot";
      room_id: string;
      snapshot: GameSnapshotTransportPayload;
    }
  | {
      v: 1;
      type: "room.move_rejected";
    }
  | {
      v: 1;
      type: "room.restore_failed";
      room_id: string;
      code: MultiplayerRestoreFailureCode;
    };

export type MultiplayerWebSocketClientMessage =
  | {
      v: 1;
      type: "room.create";
    }
  | {
      v: 1;
      type: "room.join";
      room_code: string;
    }
  | {
      v: 1;
      type: "room.move";
      from_square: string;
      to_square: string;
      promotion?: PromotionPiece;
    }
  | {
      v: 1;
      type: "room.resume";
      room_id: string;
      participant_token: string;
    };

export type DashboardTemplateResponseMessage =
  | {
      type: "dashboard_template.result";
      request_id: string;
      content: string;
    }
  | {
      type: "dashboard_template.failure";
      request_id: string;
      code: string;
    };

export type GameWebSocketServerMessage =
  | {
      type: "started";
      snapshot: GameSnapshotTransportPayload;
    }
  | {
      type: "start_failed";
      code: string;
    }
  | {
      type: "snapshot";
      snapshot: GameSnapshotTransportPayload;
    }
  | {
      type: "move_rejected";
    }
  | ({
      type: "analysis";
    } & ConfirmedAiMoveAnalysis);

export interface WebSocket_multiplayer {
  kind: "WebSocket";
  path: "/ws/multiplayer";
  serialization: "JSON frames";
  clientMessages: MultiplayerWebSocketClientMessage;
  serverMessages: MultiplayerWebSocketServerMessage;
}

export interface WebSocket_game {
  kind: "WebSocket";
  path: "/ws/game";
  serialization: "JSON frames";
  clientMessages: GameWebSocketClientMessage;
  serverMessages: GameWebSocketServerMessage;
}

export interface GameSnapshotTransportPayload {
  session_id: string;
  ply: number;
  fen: string;
  san_history: readonly string[];
  last_move: ChessMove | null;
  side_to_move: ChessColor;
  status: GameSnapshotStatus;
}

export type WebSocketFrameSerialization = "JSON";
