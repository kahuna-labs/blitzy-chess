import * as React from "react";
import {
  BrowserRouter,
  Link,
  Navigate,
  Route,
  Routes,
  useNavigate,
} from "react-router-dom";

import { AiGameScreen } from "./components/pages/AiGameScreen";
import { ModeSelectScreen } from "./components/pages/ModeSelectScreen";
import { MultiplayerGameScreen } from "./components/pages/MultiplayerGameScreen";
import { OnlineLobby } from "./components/pages/OnlineLobby";
import { SelfPlayView } from "./components/pages/SelfPlayView";
import { ROUTE_REGISTRY } from "./navigation/routeRegistry";
import { BrowserClientRuntime } from "./runtime/BrowserClientRuntime";

type RuntimeBootstrap =
  | { readonly runtime: BrowserClientRuntime; readonly failure: null }
  | { readonly runtime: null; readonly failure: string };

function useRuntimeProjection(runtime: BrowserClientRuntime) {
  const subscribe = React.useCallback(
    (listener: () => void) => runtime.subscribe(listener),
    [runtime],
  );
  const getProjection = React.useCallback(
    () => runtime.getProjection(),
    [runtime],
  );

  return React.useSyncExternalStore(subscribe, getProjection, getProjection);
}

function AiGameRoute({
  runtime,
}: {
  readonly runtime: BrowserClientRuntime;
}): React.ReactElement {
  const projection = useRuntimeProjection(runtime);

  if (
    projection.confirmedGame === null ||
    projection.multiplayerRoom !== null
  ) {
    return <Navigate to={ROUTE_REGISTRY.modeSelect.path} replace />;
  }

  return <AiGameScreen runtime={runtime} />;
}

function MultiplayerGameRoute({
  runtime,
}: {
  readonly runtime: BrowserClientRuntime;
}): React.ReactElement {
  const projection = useRuntimeProjection(runtime);

  if (projection.multiplayerRoom === null) {
    return <Navigate to={ROUTE_REGISTRY.onlineLobby.path} replace />;
  }

  return <MultiplayerGameScreen runtime={runtime} />;
}

function UnknownRoute(): React.ReactElement {
  const navigate = useNavigate();

  return (
    <main className="screen-shell">
      <section className="simple-message">
        <p className="eyebrow">404 · Off the board</p>
        <h1 className="simple-message__title">Page not found</h1>
        <p className="screen-description">
          This address does not match a Chess screen.
        </p>
        <button
          type="button"
          className="game-button game-button--primary simple-message__action"
          onClick={() =>
            navigate(ROUTE_REGISTRY.modeSelect.path, { replace: true })
          }
        >
          Back to mode selection
        </button>
      </section>
    </main>
  );
}

function BrowserStartupFailure({
  message,
}: {
  readonly message: string;
}): React.ReactElement {
  return (
    <main className="screen-shell">
      <section className="startup-failure" role="alert">
        <p className="eyebrow">Startup</p>
        <h1 className="simple-message__title">Chess could not start</h1>
        <p className="screen-description">
          The browser runtime configuration is unavailable. Correct the
          configuration and reload the application.
        </p>
        <p className="startup-failure__detail">{message}</p>
      </section>
    </main>
  );
}

function ApplicationFrame({
  runtime,
}: {
  readonly runtime: BrowserClientRuntime;
}): React.ReactElement {
  return (
    <div className="app-root">
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="app-topbar">
        <Link
          className="app-brand"
          to={ROUTE_REGISTRY.modeSelect.path}
          aria-label="Chess home"
        >
          <span className="app-brand__mark" aria-hidden="true">♞</span>
          <span className="app-brand__name">Chess</span>
        </Link>
        <p className="app-topbar__tagline">Play · learn · compete</p>
      </header>
      <div className="app-content" id="main-content" tabIndex={-1}>
        <Routes>
        <Route
          path={ROUTE_REGISTRY.modeSelect.path}
          element={
            <ModeSelectScreen
              runtime={runtime}
              aiGamePath={ROUTE_REGISTRY.aiGame.path}
              onlineLobbyPath={ROUTE_REGISTRY.onlineLobby.path}
              multiplayerGamePath={ROUTE_REGISTRY.multiplayerGame.path}
            />
          }
        />
        <Route
          path={ROUTE_REGISTRY.aiGame.path}
          element={<AiGameRoute runtime={runtime} />}
        />
        <Route
          path={ROUTE_REGISTRY.onlineLobby.path}
          element={
            <OnlineLobby
              runtime={runtime}
              multiplayerGamePath={ROUTE_REGISTRY.multiplayerGame.path}
            />
          }
        />
        <Route
          path={ROUTE_REGISTRY.multiplayerGame.path}
          element={<MultiplayerGameRoute runtime={runtime} />}
        />
        <Route path={ROUTE_REGISTRY.selfPlay.path} element={<SelfPlayView />} />
        <Route path={ROUTE_REGISTRY.notFound.path} element={<UnknownRoute />} />
        </Routes>
      </div>
    </div>
  );
}

export function App(): React.ReactElement {
  const [bootstrap] = React.useState<RuntimeBootstrap>(() => {
    try {
      return { runtime: new BrowserClientRuntime(), failure: null };
    } catch (error) {
      return {
        runtime: null,
        failure:
          error instanceof Error
            ? error.message
            : "Unknown browser runtime configuration failure.",
      };
    }
  });

  if (bootstrap.runtime === null) {
    return <BrowserStartupFailure message={bootstrap.failure} />;
  }

  const runtime = bootstrap.runtime;

  return (
    <BrowserRouter>
      <ApplicationFrame runtime={runtime} />
    </BrowserRouter>
  );
}
