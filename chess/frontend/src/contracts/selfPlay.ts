export interface SelfPlayConfirmedPlyDomSignal {
  selector: "#self-play-view[data-session-id][data-confirmed-ply]";
  attributes: {
    "data-session-id": string;
    "data-confirmed-ply": string;
  };
}

export interface SelfPlayAdvanceBrowserBridge {
  window: {
    __chessSelfPlay: {
      advance(session_id: string, confirmed_ply: number): void;
    };
  };
}
