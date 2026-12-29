import { FileIcon, fileTypeName } from "@atlas/ui";

import { baseOf } from "@/lib/paths";
import { sizeText } from "@/lib/size";
import type { CellChange, FileDiff, RowChange } from "@/lib/types";

import styles from "./history.module.css";
import { LinesView } from "./LinesView";

function sizes({ change, old_size, new_size }: FileDiff): string {
  if (change === "added") return sizeText(new_size);
  if (change === "deleted") return sizeText(old_size);
  return old_size === new_size ? sizeText(new_size) : `${sizeText(old_size)} → ${sizeText(new_size)}`;
}

const WORDS = { added: "新建", deleted: "删除", renamed: "重命名", modified: "" } as const;

function Head({ diff }: { diff: FileDiff }) {
  const { path, old_path, kind, change, added, removed } = diff;
  return (
    <div className={styles.fileHead} title={path}>
      <FileIcon kind={kind} path={path} size={15} />
      <span className="wk-cut">
        {old_path && old_path !== path && `${baseOf(old_path)} → `}
        {baseOf(path)}
      </span>
      {WORDS[change] && <span className="wk-sub">{WORDS[change]}</span>}
      <span className={styles.count}>
        {added > 0 && <span className={styles.plus}>+{added}</span>} {removed > 0 && <span className={styles.minus}>−{removed}</span>}
      </span>
    </div>
  );
}

function nothingShown(diff: FileDiff): string {
  if (diff.format_only) return "格式有调整，文字没有变化";
  if (diff.way === "size") return `${fileTypeName(diff.kind, diff.path)}　${sizes(diff)}`;
  return diff.change === "renamed" ? "内容没有变化" : "没有可显示的文字改动";
}

export function Cells({ cells }: { cells: readonly CellChange[] }) {
  return cells.map((c) => (
    <div key={`${c.sheet}!${c.cell}`} className={styles.cell}>
      <b>{[c.sheet, c.cell].filter(Boolean).join(" ")}</b>
      <span>
        {c.old && <del>{c.old}</del>}
        {c.old && c.new && " → "}
        {c.new && <ins>{c.new}</ins>}
      </span>
    </div>
  ));
}

export function Rows({ rows }: { rows: readonly RowChange[] }) {
  return rows.map((r) => (
    <div key={`${r.sheet}!${r.op}${r.row}`} className={styles.cell}>
      <b>{[r.sheet, `第 ${r.row} 行`].filter(Boolean).join(" ")}</b>
      <span>{r.op === "-" ? <del>{r.values.join("　")}</del> : <ins>{r.values.join("　")}</ins>}</span>
    </div>
  ));
}

export function DiffView({ diff }: { diff: FileDiff }) {
  const empty = !diff.hunks.length && !diff.cells.length && !diff.rows.length;
  return (
    <div className={styles.file}>
      <Head diff={diff} />
      {empty && <div className={styles.place}>{nothingShown(diff)}</div>}
      {diff.hunks.map((h, i) => (
        <div key={i}>
          {(h.label || i > 0) && <div className={styles.place}>{h.label ?? `第 ${h.new_start} 行`}</div>}
          <LinesView lines={h.lines} />
        </div>
      ))}
      <Cells cells={diff.cells} />
      <Rows rows={diff.rows} />
      {diff.truncated && <div className={styles.place}>改动较多，只显示了一部分</div>}
    </div>
  );
}
