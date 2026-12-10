export interface RoomJoinValidation {
  room_code: string;
  requiredLength: 6;
  characterSet: "unrestricted";
}

export interface MultiplayerEnvelopeValidation {
  v: 1;
  type: "room.create" | "room.join" | "room.move" | "room.resume";
}

export interface SelfPlayAdvanceBoundaryValidation {
  type: "self_play.advance";
  session_id: string;
  confirmed_ply: number;
}
