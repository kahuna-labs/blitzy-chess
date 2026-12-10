import type { PieceSymbol } from "chess.js";

const MATERIAL_VALUES: Readonly<Record<PieceSymbol, number>> = {
  p: 1,
  n: 3,
  b: 3,
  r: 5,
  q: 9,
  k: 0,
};

export function calculateMaterialDifferential(
  capturedByWhite: readonly PieceSymbol[],
  capturedByBlack: readonly PieceSymbol[],
): number {
  const whiteMaterial = capturedByWhite.reduce(
    (total, piece) => total + MATERIAL_VALUES[piece],
    0,
  );
  const blackMaterial = capturedByBlack.reduce(
    (total, piece) => total + MATERIAL_VALUES[piece],
    0,
  );

  return whiteMaterial - blackMaterial;
}

export function formatMaterialDifferential(differential: number): string {
  if (differential === 0) {
    return "Even";
  }

  return differential > 0
    ? `White +${differential}`
    : `Black +${Math.abs(differential)}`;
}
