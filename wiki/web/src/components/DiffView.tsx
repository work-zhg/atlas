import { FileIcon, fileTypeName } from "@atlas/ui";

import { t } from "@/i18n";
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

const WORDS = { added: t("diff.added"), deleted: t("diff.deleted"), renamed: t("diff.renamed"), modified: "" } as const;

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
  if (diff.format_only) return t("diff.formatOnly");
  if (diff.way === "size") return `${fileTypeName(diff.kind, diff.path)}　${sizes(diff)}`;
  return diff.change === "renamed" ? t("diff.same") : t("diff.nothing");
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
      <b>{[r.sheet, t("diff.row", { number: r.row })].filter(Boolean).join(" ")}</b>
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
          {(h.label || i > 0) && <div className={styles.place}>{h.label ?? t("diff.line", { number: h.new_start })}</div>}
          <LinesView lines={h.lines} />
        </div>
      ))}
      <Cells cells={diff.cells} />
      <Rows rows={diff.rows} />
      {diff.truncated && <div className={styles.place}>{t("diff.partial")}</div>}
    </div>
  );
}
