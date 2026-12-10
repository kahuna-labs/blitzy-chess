import {
  useCallback,
  useEffect,
  useRef,
  useSyncExternalStore,
  type ReactElement,
} from "react";

import type { IObservabilityReviewPanel } from "../../contracts/interfaces";
import { BrowserClientRuntime } from "../../runtime/BrowserClientRuntime";
import {
  ObservabilityReviewPanel as ObservabilityReviewPanelReactive,
} from "./ObservabilityReviewPanelReactive";

export function ObservabilityReviewPanel({
  runtime,
}: {
  runtime: BrowserClientRuntime;
}): ReactElement {
  const panelRef = useRef<ObservabilityReviewPanelReactive | null>(null);
  const subscribe = useCallback(
    (listener: () => void) => runtime.subscribe(listener),
    [runtime],
  );
  const getSocketState = useCallback(
    () => runtime.getObservabilitySocketState(),
    [runtime],
  );
  const socketState = useSyncExternalStore(
    subscribe,
    getSocketState,
    getSocketState,
  );

  useEffect(() => {
    const panel = panelRef.current;
    if (panel === null) {
      throw new Error("The observability review panel did not mount.");
    }

    const responseReceiver: IObservabilityReviewPanel = panel;

    //The reactive panel owns the user-initiated request, request ID, and pending/result display.
    runtime.openObservabilitySocket();

    //Register the mounted panel to receive runtime-decoded, correlated responses.
    return runtime.registerObservabilityReviewPanel(responseReceiver);
  }, [runtime]);

  return (
    <ObservabilityReviewPanelReactive
      ref={panelRef}
      runtime={runtime}
      socketState={socketState}
    />
  );
}

//
