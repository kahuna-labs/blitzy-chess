import type { ReactElement } from "react";
import type { AiDifficultyTier } from "../../types/domain";
import type {
  BrowserGameClientRuntimeProjection,
  InitialLoadRequestRuntimeState,
} from "../../types/clientRuntime";

export interface ModeSelectScreenReactiveProps {
  readonly initialLoadState: InitialLoadRequestRuntimeState;
  readonly startupState: BrowserGameClientRuntimeProjection;
  readonly startupFailureCode: string | null;
  readonly activeSessionPath: string | null;
  readonly onRetryInitialLoad: () => void;
  readonly onStartGame: (tier: AiDifficultyTier) => void;
  readonly onReturnToActiveSession: () => void;
  readonly onNavigateToOnlineLobby: () => void;
  readonly onNavigateToSelfPlay: () => void;
}

const AI_TIERS: readonly {
  tier: AiDifficultyTier;
  label: string;
  description: string;
}[] = [
  { tier: "easy", label: "Easy", description: "A relaxed game" },
  { tier: "medium", label: "Medium", description: "A balanced challenge" },
  { tier: "hard", label: "Hard", description: "Test your preparation" },
];

function renderInitialLoadStatus(
  state: InitialLoadRequestRuntimeState,
  onRetry: () => void,
): ReactElement {
  switch (state.state) {
    case "pending":
      return (
        <p className="readiness-message" data-state="pending" role="status" aria-live="polite">
          Checking server readiness…
        </p>
      );
    case "succeeded":
      return (
        <p className="readiness-message" data-state="ready" role="status" aria-live="polite">
          <span className="readiness-message__dot" aria-hidden="true" />
          Server is ready.
        </p>
      );
    case "http_failed":
      return (
        <div className="feedback-toast" data-kind="error" role="alert">
          <span className="feedback-toast__icon" aria-hidden="true">!</span>
          <p>Server readiness request failed (HTTP {state.statusCode}).</p>
          <button className="text-button" type="button" onClick={onRetry}>
            Retry
          </button>
        </div>
      );
    case "transport_failed":
      return (
        <div className="feedback-toast" data-kind="error" role="alert">
          <span className="feedback-toast__icon" aria-hidden="true">!</span>
          <p>The server readiness check could not be completed.</p>
          <button className="text-button" type="button" onClick={onRetry}>
            Retry
          </button>
        </div>
      );
  }
}

export function ModeSelectScreenReactive({
  initialLoadState,
  startupState,
  startupFailureCode,
  activeSessionPath,
  onRetryInitialLoad,
  onStartGame,
  onReturnToActiveSession,
  onNavigateToOnlineLobby,
  onNavigateToSelfPlay,
}: ModeSelectScreenReactiveProps): ReactElement {
  let startupMessage: string;

  if (startupState.startupPending) {
    startupMessage = "Starting your game…";
  } else if (startupFailureCode !== null) {
    startupMessage = `Game startup failed (${startupFailureCode}). Choose a tier to try again.`;
  } else if (startupState.multiplayerRoom !== null) {
    startupMessage = "An online room is active. Return to it to continue.";
  } else if (startupState.confirmedGame !== null) {
    startupMessage = "An AI game is active. Return to it to continue.";
  } else {
    switch (startupState.gameConnectionState) {
      case "pending":
        startupMessage = "Connecting to the game server…";
        break;
      case "ready":
        startupMessage = "Game connection ready.";
        break;
      case "unavailable":
        startupMessage =
          "Game connection unavailable. Choose a tier to try again.";
        break;
    }
  }

  return (
    <main className="screen-shell mode-screen">
      <section
        aria-labelledby="mode-select-title"
        className="mode-page"
      >
        <header className="mode-hero">
          <p className="eyebrow"><span aria-hidden="true">♜</span> The board is yours</p>
          <h1 id="mode-select-title" className="mode-hero__title">
            Choose how to play
          </h1>
          <p className="mode-hero__description">
            Find your pace, meet a worthy opponent, or follow the game from the sidelines.
          </p>
        </header>

        <div className="mode-runtime-state" aria-label="Server readiness">
          {renderInitialLoadStatus(initialLoadState, onRetryInitialLoad)}
          <p
            className="startup-message"
            role="status"
            aria-live="polite"
            aria-busy={startupState.startupPending}
          >
            {startupMessage}
          </p>
        </div>

        <section aria-labelledby="ai-game-title" className="mode-section">
          <div className="mode-section__heading">
            <div>
              <p className="eyebrow">Single player</p>
              <h2 id="ai-game-title" className="mode-section__title">
                Play against AI
              </h2>
            </div>
            <span className="mode-section__aside">Choose a level</span>
          </div>
          <div className="mode-tier-grid">
            {AI_TIERS.map(({ tier, label, description }) => (
              <button
                key={tier}
                type="button"
                disabled={
                  startupState.startupPending || activeSessionPath !== null
                }
                onClick={() => onStartGame(tier)}
                className="mode-tier-button"
              >
                <span className="mode-tier-button__label">{label}</span>
                <span className="mode-tier-button__description">{description}</span>
                <span className="mode-tier-button__arrow" aria-hidden="true">↗</span>
              </button>
            ))}
          </div>
          {activeSessionPath !== null && (
            <button
              type="button"
              className="game-button game-button--primary mode-return-button"
              onClick={onReturnToActiveSession}
            >
              <span aria-hidden="true">↩</span>
              {startupState.multiplayerRoom !== null
                ? "Return to online game"
                : "Return to AI game"}
            </button>
          )}
        </section>

        <nav aria-label="Other ways to play" className="mode-secondary-nav">
          <div className="mode-secondary-nav__intro">
            <p className="eyebrow">More ways to play</p>
            <p>Take the match online or watch the engine think.</p>
          </div>
          <button
            type="button"
            onClick={onNavigateToOnlineLobby}
            className="mode-link-button"
          >
            <span className="mode-link-button__icon" aria-hidden="true">♟</span>
            <span>Play online</span>
            <span className="mode-link-button__arrow" aria-hidden="true">→</span>
          </button>
          <button
            type="button"
            onClick={onNavigateToSelfPlay}
            className="mode-link-button"
          >
            <span className="mode-link-button__icon" aria-hidden="true">◉</span>
            <span>Watch self-play</span>
            <span className="mode-link-button__arrow" aria-hidden="true">→</span>
          </button>
        </nav>
      </section>
    </main>
  );
}
