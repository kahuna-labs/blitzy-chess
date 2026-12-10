import { useLayoutEffect } from "react";
import type { IBrowserClientRuntime } from "../../contracts/interfaces";
import type {
  SelfPlayAdvanceBrowserBridge,
  SelfPlayConfirmedPlyDomSignal,
} from "../../contracts/selfPlay";
import type { ConfirmedAiMoveAnalysis } from "../../types/domain";
import type { ConfirmedGameClientProjection } from "../../types/clientRuntime";

declare global {
  interface Window {
    __chessSelfPlay?: SelfPlayAdvanceBrowserBridge["window"]["__chessSelfPlay"];
  }
}

type SelfPlayViewReactiveProps = {
  confirmedGame: ConfirmedGameClientProjection | null;
  latestAnalysis: ConfirmedAiMoveAnalysis | null;
  runtime: IBrowserClientRuntime;
};

function formatMove(move: ConfirmedAiMoveAnalysis["analysis"]["alternatives"][number]["move"]): string {
  return `${move.fromSquare}${move.toSquare}${move.promotion ?? ""}`;
}

export function SelfPlayViewReactive({
  confirmedGame,
  latestAnalysis,
  runtime,
}: SelfPlayViewReactiveProps): JSX.Element {
  useLayoutEffect(() => {
    const bridge: SelfPlayAdvanceBrowserBridge["window"]["__chessSelfPlay"] = {
      advance(session_id, confirmed_ply) {
        runtime.advanceSelfPlay(session_id, confirmed_ply);
      },
    };

    window.__chessSelfPlay = bridge;

    return () => {
      if (window.__chessSelfPlay === bridge) {
        delete window.__chessSelfPlay;
      }
    };
  }, [runtime]);

  const markerSignal: SelfPlayConfirmedPlyDomSignal | null =
    confirmedGame === null
      ? null
      : {
          selector: "#self-play-view[data-session-id][data-confirmed-ply]",
          attributes: {
            "data-session-id": confirmedGame.sessionId,
            "data-confirmed-ply": String(confirmedGame.ply),
          },
        };

  const matchingAnalysis =
    confirmedGame !== null &&
    latestAnalysis !== null &&
    latestAnalysis.sessionId === confirmedGame.sessionId &&
    latestAnalysis.ply === confirmedGame.ply
      ? latestAnalysis.analysis
      : null;

  return (
    <section
      id="self-play-view"
      aria-label="Self-play view"
      {...(markerSignal?.attributes ?? {})}
    >
      <h1>Self-play</h1>

      {confirmedGame !== null && (
        <p>
          Session {confirmedGame.sessionId} · Ply {confirmedGame.ply} ·{" "}
          {confirmedGame.status.kind}
        </p>
      )}

      {matchingAnalysis !== null && (
        <section aria-labelledby="self-play-analysis-heading">
          <h2 id="self-play-analysis-heading">Move analysis</h2>
          <p>{matchingAnalysis.why}</p>

          <dl>
            <div>
              <dt>Material</dt>
              <dd>{matchingAnalysis.evaluation.materialCp} cp</dd>
            </div>
            <div>
              <dt>Piece-square</dt>
              <dd>{matchingAnalysis.evaluation.pieceSquareCp} cp</dd>
            </div>
            <div>
              <dt>Pawn structure</dt>
              <dd>{matchingAnalysis.evaluation.pawnStructureCp} cp</dd>
            </div>
            <div>
              <dt>King safety</dt>
              <dd>{matchingAnalysis.evaluation.kingSafetyCp} cp</dd>
            </div>
            <div>
              <dt>Mobility</dt>
              <dd>{matchingAnalysis.evaluation.mobilityCp} cp</dd>
            </div>
            <div>
              <dt>Total</dt>
              <dd>{matchingAnalysis.evaluation.totalCp} cp</dd>
            </div>
          </dl>

          {matchingAnalysis.alternatives.length > 0 && (
            <ol aria-label="Alternative moves">
              {matchingAnalysis.alternatives.map((alternative) => (
                <li key={formatMove(alternative.move)}>
                  {formatMove(alternative.move)} — {alternative.scoreCp} cp
                </li>
              ))}
            </ol>
          )}
        </section>
      )}
    </section>
  );
}
