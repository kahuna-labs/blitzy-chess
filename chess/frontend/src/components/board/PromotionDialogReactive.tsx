import React from "react";
import type { IPromotionDialog } from "../../contracts/interfaces";
import type { ChessMove, PromotionPiece } from "../../types/domain";

type PromotionDialogProps = Pick<IPromotionDialog, "choosePromotion"> & {
  stagedMove: ChessMove;
};

const PROMOTION_CHOICES: ReadonlyArray<{
  piece: PromotionPiece;
  label: string;
}> = [
  { piece: "q", label: "Queen" },
  { piece: "r", label: "Rook" },
  { piece: "b", label: "Bishop" },
  { piece: "n", label: "Knight" },
];

export function PromotionDialog({
  stagedMove,
  choosePromotion,
}: PromotionDialogProps): React.ReactElement {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">
      <section
        aria-labelledby="promotion-dialog-title"
        aria-modal="true"
        className="w-full max-w-sm rounded-xl bg-[#1e1e1e] p-6 text-white shadow-2xl"
        role="dialog"
      >
        <h2
          className="text-xl font-semibold"
          id="promotion-dialog-title"
        >
          Choose a promotion piece
        </h2>
        <p className="mt-2 text-sm text-white/75">
          Promote the pawn moving from {stagedMove.fromSquare} to{" "}
          {stagedMove.toSquare}.
        </p>
        <div className="mt-5 grid grid-cols-2 gap-3">
          {PROMOTION_CHOICES.map((choice, index) => (
            <button
              autoFocus={index === 0}
              className="rounded-lg bg-white px-4 py-3 font-medium text-[#1e1e1e] hover:bg-[#EED8B5] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#EED8B5]"
              key={choice.piece}
              onClick={() => choosePromotion(choice.piece)}
              type="button"
            >
              {choice.label}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
