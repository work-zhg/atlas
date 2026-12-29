"use client";

import { useMemo } from "react";

import styles from "./preview.module.css";

const LINES_PER_BLOCK = 200;

export function CodeView({ text }: { text: string }) {
  const blocks = useMemo(() => {
    const lines = text.replace(/\r?\n$/, "").split(/\r?\n/);
    return Array.from({ length: Math.ceil(lines.length / LINES_PER_BLOCK) }, (_, i) => lines.slice(i * LINES_PER_BLOCK, (i + 1) * LINES_PER_BLOCK));
  }, [text]);
  return (
    <div className={styles.code}>
      {blocks.map((lines, b) => (
        <div key={b} className={styles.codeBlock} style={{ counterReset: `line ${b * LINES_PER_BLOCK}`, containIntrinsicSize: `auto ${lines.length * 24}px` }}>
          {lines.map((line, i) => (
            <div key={i} className={styles.codeLine}>
              {line || " "}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
