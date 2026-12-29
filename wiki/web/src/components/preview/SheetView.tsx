"use client";

import { type MouseEvent, type UIEvent, useEffect, useMemo, useRef, useState } from "react";

import { t } from "@/i18n";
import { cellAt as placeOf, columnName, columnWidths, isNumber, type Range, rangeName, rangeOf, rangeText } from "@/lib/cells";
import { rowWith } from "@/lib/cite";
import type { CellChange, FileDiff, Sheet } from "@/lib/types";

import type { Quote } from "./quote";
import styles from "./preview.module.css";

const ROW_PX = 30;
const SPARE_ROWS = 12;
const MIN_ROWS = 10;
const MIN_COLUMNS = 6;
const HEAD_PX = 48;
const MARK_ROOM = "    ";

interface Marks {
  cells: Map<string, CellChange>;
  added: Set<number>;
  first?: number;
}

const NO_MARKS: Marks = { cells: new Map(), added: new Set() };
const keyOf = (r: number, c: number) => `${r}:${c}`;

function marksIn(sheet: string, { cells, rows }: Pick<FileDiff, "cells" | "rows">): Marks {
  const changed = new Map(
    cells.filter((x) => x.sheet === sheet).map((x) => {
      const { r, c } = placeOf(x.cell);
      return [keyOf(r, c), x];
    }),
  );
  const added = new Set(rows.filter((x) => x.sheet === sheet && x.op === "+").map((x) => x.row - 1));
  const touched = [...added, ...[...changed.values()].map((x) => placeOf(x.cell).r)];
  return { cells: changed, added, first: touched.length ? Math.min(...touched) : undefined };
}

interface SheetViewProps {
  sheets: Sheet[];
  changes?: Pick<FileDiff, "cells" | "rows">;
  cited?: string;
  onQuote: (quote: Quote | null) => void;
}

export function SheetView({ sheets, changes, cited, onQuote }: SheetViewProps) {
  const found = useMemo(() => (cited ? rowWith(sheets, cited) : null), [sheets, cited]);
  const marks = useMemo(() => sheets.map((s) => (changes ? marksIn(s.name, changes) : NO_MARKS)), [sheets, changes]);
  const [index, setIndex] = useState(() => found?.sheet ?? Math.max(0, marks.findIndex((m) => m.first !== undefined)));
  const sheet = sheets[Math.min(index, sheets.length - 1)];
  if (!sheet) return <p className="wk-muted">{t("markdown.empty")}</p>;
  return (
    <div className={styles.sheet}>
      <Grid key={index} sheet={sheet} marks={marks[index] ?? NO_MARKS} cited={found?.sheet === index ? found.row : undefined} onQuote={onQuote} />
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
              {marks[i]?.first !== undefined && <i className={styles.dot} title={t("diff.changed")} />}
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

interface GridProps {
  sheet: Sheet;
  marks: Marks;
  cited?: number;
  onQuote: (quote: Quote | null) => void;
}

function Grid({ sheet, marks, cited, onQuote }: GridProps) {
  const { rows, name, truncated } = sheet;
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ top: 0, height: 640 });
  const [from, setFrom] = useState<Cell | null>(null);
  const [picked, setPicked] = useState<Range | null>(null);
  const columns = useMemo(() => Math.max(MIN_COLUMNS, ...rows.map((r) => r.length)), [rows]);
  const widths = useMemo(() => {
    const both = [...marks.cells.values()].map((x) => {
      const row: string[] = [];
      row[placeOf(x.cell).c] = `${x.old}${MARK_ROOM}${x.new}`;
      return row;
    });
    return columnWidths([...both, ...rows], columns);
  }, [rows, columns, marks]);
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

  const goTo = cited ?? marks.first;
  useEffect(() => {
    if (goTo !== undefined && box.current) box.current.scrollTop = goTo * ROW_PX - box.current.clientHeight / 3;
  }, [goTo]);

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
              <tr key={r} data-added={marks.added.has(r) || undefined} data-cited={r === cited || undefined}>
                <th>{r + 1}</th>
                {widths.map((_, c) => {
                  const text = rows[r]?.[c] ?? "";
                  const change = marks.cells.get(keyOf(r, c));
                  return (
                    <td key={c} data-r={r} data-c={c} data-on={inside(r, c) || undefined} data-number={isNumber(text) || undefined}>
                      {change ? (
                        <>
                          {change.old && <del>{change.old}</del>}
                          {change.new && <ins>{change.new}</ins>}
                        </>
                      ) : (
                        text
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
            {last < count && <tr style={{ height: (count - last) * ROW_PX }} />}
          </tbody>
        </table>
      </div>
      {truncated && <div className={styles.more}>{t("preview.partialText")}</div>}
    </>
  );
}
