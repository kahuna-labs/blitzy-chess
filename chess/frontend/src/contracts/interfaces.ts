import type { PromotionPiece } from "../types/domain";
import type { BrowserSocketState } from "../types/clientRuntime";

export interface IOnlineLobby {
  enableRoomActions(...args: unknown[]): void;
  handleRoomCreationResult(...args: unknown[]): void;
  handleRoomAdmissionResult(...args: unknown[]): void;
}

export interface IObservabilityReviewPanel {
  handleTemplateResponse(...args: unknown[]): void;
}

export interface IModeSelectScreen {
  handleInitialLoadResult(...args: unknown[]): void;
}

export interface IInitialLoadInterface {
  receiveInitialLoadResult(...args: unknown[]): void;
}

export interface IPromotionDialog {
  choosePromotion(piece: PromotionPiece): void;
}

export interface IThreeDimensionalBoard {
  render(...args: unknown[]): void;
  requestOrientationToggle(...args: unknown[]): void;
  completePromotion(...args: unknown[]): void;
}

export interface IAiGameScreen {
  submitMoveIntent(...args: unknown[]): void;
  toggleOrientation(...args: unknown[]): void;
}

export interface IBrowserClientRuntime {
  requestInitialLoad(...args: unknown[]): void;
  closeGameSocket(): void;
  getObservabilitySocketState(): BrowserSocketState;
  start_game(...args: unknown[]): void;
  sendRoomCreate(...args: unknown[]): void;
  sendRoomJoin(...args: unknown[]): void;
  requestResignation(...args: unknown[]): void;
  submitMove(...args: unknown[]): void;
  send_game_move(...args: unknown[]): void;
  submitRoomMove(...args: unknown[]): void;
  advanceSelfPlay(...args: unknown[]): void;
  requestDashboardTemplate(...args: unknown[]): void;
}

export interface ISelfPlayView {
  handleAnalysisMessage(...args: unknown[]): void;
  toggleOrientation(...args: unknown[]): void;
}

export interface ITwoDimensionalBoard {
  render(...args: unknown[]): void;
  completePromotion(...args: unknown[]): void;
}

export interface IMultiplayerGameScreen {
  toggleOrientation(...args: unknown[]): void;
  clearRejectedMoveInteraction(...args: unknown[]): void;
}
