// This runtime has no account login. Multiplayer admission is the server-issued
// room identity held in BrowserClientRuntime, not a browser-created route value.
export const ROUTE_REGISTRY = {
  modeSelect: {
    path: "/",
    parent: "application",
    requires: "browser-runtime",
    fallback: "render-in-place-with-retryable-initial-load-state",
  },
  aiGame: {
    path: "/game",
    parent: "application",
    requires: "confirmed-game-without-room-admission",
    fallback: "redirect-to-mode-select",
  },
  onlineLobby: {
    path: "/online",
    parent: "application",
    requires: "browser-runtime",
    fallback: "render-connection-state-and-disable-room-actions",
  },
  multiplayerGame: {
    path: "/multiplayer",
    parent: "application",
    requires: "server-issued-room-membership",
    fallback: "redirect-to-online-lobby",
  },
  selfPlay: {
    path: "/self-play",
    parent: "application",
    requires: "validated-self-play-configuration",
    fallback: "render-startup-failure-in-place",
  },
  notFound: {
    path: "*",
    parent: "application",
    requires: "none",
    fallback: "render-not-found-with-mode-select-link",
  },
} as const;

export type RouteRegistryKey = keyof typeof ROUTE_REGISTRY;

export function routePath(
  route: Exclude<RouteRegistryKey, "notFound">,
): string {
  return ROUTE_REGISTRY[route].path;
}
