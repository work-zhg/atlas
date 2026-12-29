import { useMemo } from "react";

import { partsOf } from "@/lib/lines";
import type { Line } from "@/lib/types";

import styles from "./history.module.css";

const LINES_PER_BLOCK = 200;
const ROW_PX = 24;

export function LinesView({ lines, numbered = false }: { lines: readonly Line[]; numbered?: boolean }) {
  const blocks = useMemo(() => {
    let number = 0;
    const rows = lines.map((line) => ({ line, lead: line.op === "-" ? "−" : numbered ? String(++number) : line.op }));
    return Array.from({ length: Math.ceil(rows.length / LINES_PER_BLOCK) }, (_, n) => rows.slice(n * LINES_PER_BLOCK, (n + 1) * LINES_PER_BLOCK));
  }, [lines, numbered]);
  return blocks.map((rows, b) => (
    <div key={b} className={styles.lines} data-numbered={numbered || undefined} style={{ containIntrinsicSize: `auto ${rows.length * ROW_PX}px` }}>
      {rows.map(({ line, lead }, n) => (
        <div key={n} className={styles.line} data-op={line.op}>
          <i>{lead}</i>
          <span>{partsOf(line).map(({ op, text }, k) => (op === " " ? text : <em key={k}>{text}</em>))}</span>
        </div>
      ))}
    </div>
  ));
}
