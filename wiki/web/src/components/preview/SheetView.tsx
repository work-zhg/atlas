"use client";

import { type MouseEvent, type UIEvent, useEffect, useMemo, useRef, useState } from "react";

import { columnName, columnWidths, isNumber, type Range, rangeName, rangeOf, rangeText } from "@/lib/cells";
import type { Sheet } from "@/lib/types";

import type { Quote } from "./quote";
import styles from "./preview.module.css";

const ROW_PX = 30;
const SPARE_ROWS = 12;
const MIN_ROWS = 10;
const MIN_COLUMNS = 6;
const HEAD_PX = 48;

export function SheetView({ sheets, onQuote }: { sheets: Sheet[]; onQuote: (quote: Quote | null) => void }) {
  const [index, setIndex] = useState(0);
  const sheet = sheets[Math.min(index, sheets.length - 1)];
  if (!sheet) return <p className="wk-muted">暂无内容</p>;
  return (
    <div className={styles.sheet}>
      <Grid key={index} sheet={sheet} onQuote={onQuote} />
      {(sheets.length > 1 || sheet.name) && (
        <div className={styles.tabs} role="tablist">
          {sheets.map((s, i) => (
            <button
              key={i}
              type="button"
              role="tab"
              aria-selected={s === sheet}
              onClick={() => {
                onQuote(null);
                setIndex(i);
              }}
            >
              {s.name}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

type Cell = { r: number; c: number };

function cellAt(e: MouseEvent): Cell | null {
  const td = (e.target as HTMLElement).closest<HTMLElement>("td[data-r]");
  return td ? { r: Number(td.dataset.r), c: Number(td.dataset.c) } : null;
}

function Grid({ sheet, onQuote }: { sheet: Sheet; onQuote: (quote: Quote | null) => void }) {
  const { rows, name, truncated } = sheet;
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ top: 0, height: 640 });
  const [from, setFrom] = useState<Cell | null>(null);
  const [picked, setPicked] = useState<Range | null>(null);
  const columns = useMemo(() => Math.max(MIN_COLUMNS, ...rows.map((r) => r.length)), [rows]);
  const widths = useMemo(() => columnWidths(rows, columns), [rows, columns]);
  const count = Math.max(rows.length, MIN_ROWS);
  const first = Math.max(0, Math.floor(view.top / ROW_PX) - SPARE_ROWS);
  const last = Math.min(count, Math.ceil((view.top + view.height) / ROW_PX) + SPARE_ROWS);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const seen = new ResizeObserver(() => setView((v) => ({ ...v, height: el.clientHeight })));
    seen.observe(el);
    return () => seen.disconnect();
  }, []);

  useEffect(() => {
    if (!from) return;
    const drop = () => setFrom(null);
    window.addEventListener("mouseup", drop);
    return () => window.removeEventListener("mouseup", drop);
  }, [from]);

  const scroll = (e: UIEvent<HTMLDivElement>) => {
    const { scrollTop, clientHeight } = e.currentTarget;
    setView({ top: scrollTop, height: clientHeight });
  };
  const start = (e: MouseEvent) => {
    const at = cellAt(e);
    if (!at || e.button !== 0) return;
    setFrom(at);
    setPicked(rangeOf(at, at));
    onQuote(null);
  };
  const move = (e: MouseEvent) => {
    const at = from && cellAt(e);
    if (from && at) setPicked(rangeOf(from, at));
  };
  const finish = (e: MouseEvent) => {
    const at = from && cellAt(e);
    if (!from || !at) return;
    const range = rangeOf(from, at);
    const text = rangeText(rows, range);
    onQuote(text.trim() ? { text: `${[name, rangeName(range)].filter(Boolean).join(" / ")}\n${text}`, x: e.clientX, y: e.clientY } : null);
  };

  const inside = (r: number, c: number) => !!picked && r >= picked.r1 && r <= picked.r2 && c >= picked.c1 && c <= picked.c2;
  return (
    <>
      <div className={styles.cellBar}>
        <span>{picked && rangeName(picked)}</span>
        <span className="wk-cut">{picked && rows[picked.r1]?.[picked.c1]}</span>
      </div>
      <div ref={box} className={styles.grid} onScroll={scroll} onMouseDown={start} onMouseOver={move} onMouseUp={finish}>
        <table style={{ width: HEAD_PX + widths.reduce((a, b) => a + b, 0) }}>
          <colgroup>
            <col style={{ width: HEAD_PX }} />
            {widths.map((w, c) => (
              <col key={c} style={{ width: w }} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th />
              {widths.map((_, c) => (
                <th key={c}>{columnName(c)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {first > 0 && <tr style={{ height: first * ROW_PX }} />}
            {Array.from({ length: last - first }, (_, i) => first + i).map((r) => (
              <tr key={r}>
                <th>{r + 1}</th>
                {widths.map((_, c) => {
                  const text = rows[r]?.[c] ?? "";
                  return (
                    <td key={c} data-r={r} data-c={c} data-on={inside(r, c) || undefined} data-number={isNumber(text) || undefined}>
                      {text}
                    </td>
                  );
                })}
              </tr>
            ))}
            {last < count && <tr style={{ height: (count - last) * ROW_PX }} />}
          </tbody>
        </table>
      </div>
      {truncated && <div className={styles.more}>内容较多，只显示了一部分，完整内容请下载后查看</div>}
    </>
  );
}
