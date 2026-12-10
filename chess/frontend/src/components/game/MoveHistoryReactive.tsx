import { useEffect, useRef } from "react";
import type { ReactElement } from "react";

interface MoveHistoryProps {
  sanHistory: readonly string[];
}

export function MoveHistory({
  sanHistory,
}: MoveHistoryProps): ReactElement {
  const historyContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const historyContainer = historyContainerRef.current;
    if (historyContainer !== null) {
      historyContainer.scrollTop = historyContainer.scrollHeight;
    }
  }, [sanHistory]);

  const moveRows = Array.from(
    { length: Math.ceil(sanHistory.length / 2) },
    (_, rowIndex) => ({
      moveNumber: rowIndex + 1,
      whiteSan: sanHistory[rowIndex * 2]!,
      blackSan: sanHistory[rowIndex * 2 + 1] ?? "",
    }),
  );

  return (
    <div
      ref={historyContainerRef}
      className="move-history max-h-64 overflow-y-auto"
      role="region"
      aria-label="Move history"
    >
      {moveRows.length === 0 && (
        <p className="move-history__empty" role="status">
          Moves will appear here once the game begins.
        </p>
      )}
      <table
        className="move-history__table w-full"
        aria-label="Move history: White and Black moves by move number"
      >
        <caption className="sr-only">Move history</caption>
        <tbody>
          {moveRows.map(({ moveNumber, whiteSan, blackSan }) => (
            <tr className="move-history__row" key={moveNumber}>
              <th className="move-history__number" scope="row">
                {moveNumber}.
              </th>
              <td className="move-history__white" aria-label="White move">
                {whiteSan}
              </td>
              <td className="move-history__black" aria-label="Black move">
                {blackSan}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
