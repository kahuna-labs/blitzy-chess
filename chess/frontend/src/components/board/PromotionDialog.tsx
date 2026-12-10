import type { ReactElement } from "react";

import type { IPromotionDialog } from "../../contracts/interfaces";
import type { ChessMove, PromotionPiece } from "../../types/domain";
import "../../styles/application.css";

type PromotionDialogProps = Pick<IPromotionDialog, "choosePromotion"> & {
  stagedMove: ChessMove;
};

const PROMOTION_CHOICES: readonly {
  piece: PromotionPiece;
  label: string;
}[] = [
  { piece: "q", label: "Queen" },
  { piece: "r", label: "Rook" },
  { piece: "b", label: "Bishop" },
  { piece: "n", label: "Knight" },
];

export function PromotionDialog({
  stagedMove,
  choosePromotion: returnChoice,
}: PromotionDialogProps): ReactElement {
  //  Return the selected promotion code to the staged move path without submitting or changing game state.
  function choosePromotion(piece: PromotionPiece): void {
    returnChoice(piece);
  }

  return (
    <div className="promotion-dialog-backdrop">
      <section
        aria-labelledby="promotion-dialog-title"
        aria-modal="true"
        className="promotion-dialog"
        role="dialog"
      >
        <h2 className="promotion-dialog__title" id="promotion-dialog-title">
          Choose a promotion piece
        </h2>

        <p>
          Promote the pawn moving from {stagedMove.fromSquare} to{" "}
          {stagedMove.toSquare}.
        </p>

        <div className="promotion-dialog__choices">
          {PROMOTION_CHOICES.map(({ piece, label }, index) => (
            <button
              autoFocus={index === 0}
              className="promotion-choice"
              key={piece}
              onClick={() => choosePromotion(piece)}
              type="button"
            >
              <span aria-hidden="true" className="promotion-choice__piece">
                {piece.toUpperCase()}
              </span>
              <span className="promotion-choice__label">{label}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
