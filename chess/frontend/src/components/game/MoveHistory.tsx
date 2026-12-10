import type { ReactElement } from "react";
import { MoveHistory as MoveHistoryReactive } from "./MoveHistoryReactive";

interface MoveHistoryProps {
  sanHistory: readonly string[];
}

export function MoveHistory({
  sanHistory,
}: MoveHistoryProps): ReactElement {
  // The reactive panel pairs the supplied SAN in order and follows new entries by scrolling to the latest one.
  return <MoveHistoryReactive sanHistory={sanHistory} />;
}

// 
