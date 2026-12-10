import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import type { ReactElement } from "react";
import { useNavigate } from "react-router-dom";

import { InitialLoadInterface } from "../../interfaces/InitialLoadInterface";
import type { BrowserClientRuntime } from "../../runtime/BrowserClientRuntime";
import type { IModeSelectScreen } from "../../contracts/interfaces";
import type { InitialLoadRequestRuntimeState } from "../../types/clientRuntime";
import type { AiDifficultyTier } from "../../types/domain";
import { ROUTE_REGISTRY } from "../../navigation/routeRegistry";
import { ModeSelectScreenReactive } from "./ModeSelectScreenReactive";

type ModeSelectScreenProps = {
  readonly runtime: BrowserClientRuntime;
  readonly aiGamePath: string;
  readonly onlineLobbyPath: string;
  readonly multiplayerGamePath: string;
};

type InitialLoadOutcome = Exclude<
  InitialLoadRequestRuntimeState,
  { state: "pending" }
>;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isInitialLoadOutcome(value: unknown): value is InitialLoadOutcome {
  if (!isRecord(value) || typeof value.state !== "string") {
    return false;
  }

  switch (value.state) {
    case "succeeded":
      return (
        isRecord(value.response) &&
        value.response.status === "ready"
      );
    case "http_failed":
      return typeof value.statusCode === "number";
    case "transport_failed":
      return true;
    default:
      return false;
  }
}

function requireSingleArgument(args: readonly unknown[]): unknown {
  if (args.length !== 1) {
    throw new TypeError("The initial-load result handler requires one argument.");
  }

  return args[0];
}

export function ModeSelectScreen({
  runtime,
  aiGamePath,
  onlineLobbyPath,
  multiplayerGamePath,
}: ModeSelectScreenProps): ReactElement {
  const navigate = useNavigate();

  const subscribe = useCallback(
    (listener: () => void) => runtime.subscribe(listener),
    [runtime],
  );
  const getProjection = useCallback(
    () => runtime.getProjection(),
    [runtime],
  );
  const projection = useSyncExternalStore(
    subscribe,
    getProjection,
    getProjection,
  );

  const [initialLoadState, setInitialLoadState] =
    useState<InitialLoadRequestRuntimeState>({ state: "pending" });
  const [pendingStartTier, setPendingStartTier] =
    useState<AiDifficultyTier | null>(null);
  const [localStartFailure, setLocalStartFailure] = useState<string | null>(
    null,
  );

  const modeSelectScreen = useMemo<IModeSelectScreen>(
    () => ({
      handleInitialLoadResult(...args: unknown[]): void {
        // 
        const result = requireSingleArgument(args);

        if (!isInitialLoadOutcome(result)) {
          throw new TypeError("Invalid initial-load result.");
        }

        setInitialLoadState(result);
      },
    }),
    [setInitialLoadState],
  );

  const initialLoadInterface = useMemo(
    () => new InitialLoadInterface(modeSelectScreen),
    [modeSelectScreen],
  );

  useEffect(() => {
    // 
    const unregister = runtime.registerInitialLoadInterface(
      initialLoadInterface,
    );

    setInitialLoadState({ state: "pending" });
    void runtime.requestInitialLoad();

    return unregister;
  }, [initialLoadInterface, runtime]);

  const retryInitialLoad = useCallback((): void => {
    setInitialLoadState({ state: "pending" });
    void runtime.requestInitialLoad();
  }, [runtime]);

  const startupFailureCode =
    localStartFailure ?? runtime.getStartupFailureCode();

  useEffect(() => {
    if (pendingStartTier === null) {
      return;
    }

    if (projection.confirmedGame !== null) {
      setPendingStartTier(null);

      navigate(aiGamePath);
      return;
    }

    if (startupFailureCode !== null) {
      setPendingStartTier(null);
      return;
    }

    if (projection.startupPending) {
      return;
    }

    if (projection.gameConnectionState === "unavailable") {
      // 
      setLocalStartFailure(
        "Game connection unavailable. Choose a tier to try again.",
      );
      setPendingStartTier(null);
      return;
    }

    if (projection.gameConnectionState !== "ready") {
      return;
    }

    // 
    try {
      runtime.start_game(pendingStartTier);
    } catch (failure) {
      if (!(failure instanceof Error)) {
        throw failure;
      }

      setLocalStartFailure(failure.message);
      setPendingStartTier(null);
    }
  }, [
    aiGamePath,
    navigate,
    pendingStartTier,
    projection.confirmedGame,
    projection.gameConnectionState,
    projection.startupPending,
    runtime,
    startupFailureCode,
  ]);

  const startAiGame = useCallback(
    (tier: AiDifficultyTier): void => {
      if (
        projection.startupPending ||
        projection.confirmedGame !== null ||
        projection.multiplayerRoom !== null ||
        pendingStartTier !== null
      ) {
        return;
      }

      setLocalStartFailure(null);
      try {
        runtime.openGameSocket();
        setPendingStartTier(tier);
      } catch (failure) {
        if (!(failure instanceof Error)) {
          throw failure;
        }

        setLocalStartFailure(failure.message);
      }
    },
    [pendingStartTier, projection, runtime],
  );

  const activeSessionPath =
    projection.multiplayerRoom !== null
      ? multiplayerGamePath
      : projection.confirmedGame !== null
        ? aiGamePath
        : null;

  const returnToActiveSession = useCallback((): void => {
    if (activeSessionPath !== null) {
      navigate(activeSessionPath);
    }
  }, [activeSessionPath, navigate]);

  const navigateToOnlineLobby = useCallback((): void => {
    navigate(onlineLobbyPath);
  }, [navigate, onlineLobbyPath]);

  const startupState = useMemo(
    () => ({
      ...projection,
      startupPending:
        projection.startupPending || pendingStartTier !== null,
    }),
    [pendingStartTier, projection],
  );

  return (
    <ModeSelectScreenReactive
      initialLoadState={initialLoadState}
      startupState={startupState}
      startupFailureCode={startupFailureCode}
      activeSessionPath={activeSessionPath}
      onRetryInitialLoad={retryInitialLoad}
      onStartGame={startAiGame}
      onReturnToActiveSession={returnToActiveSession}
      onNavigateToOnlineLobby={navigateToOnlineLobby}
      onNavigateToSelfPlay={() =>
        navigate(ROUTE_REGISTRY.selfPlay.path)
      }
    />
  );
}

// 
