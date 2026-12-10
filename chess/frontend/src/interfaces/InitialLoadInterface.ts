import type { IModeSelectScreen, IInitialLoadInterface } from "../contracts/interfaces";
import type { InitialLoadRequestRuntimeState } from "../types/clientRuntime";

export class InitialLoadInterface implements IInitialLoadInterface {
  constructor(private readonly modeSelectScreen: IModeSelectScreen) {}

  receiveInitialLoadResult(result: InitialLoadRequestRuntimeState): void {
    switch (result.state) {
      case "pending":
        // ModeSelectScreen sets its pending state when it initiates the request.
        return;
      case "succeeded":
      case "http_failed":
      case "transport_failed":
        // 
        this.modeSelectScreen.handleInitialLoadResult(result);
        return;
    }
  }
}
