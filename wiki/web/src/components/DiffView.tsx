import type { ReactNode } from "react";

import { typeName, sizeText } from "@/lib/kinds";
import { baseOf } from "@/lib/paths";
import type { FileDiff, Line } from "@/lib/types";

import { FileIcon } from "./bits";
import styles from "./history.module.css";

function marked({ text, marks }: Line): ReactNode {
  const parts: ReactNode[] = [];
  let at = 0;
  for (const [start, end] of marks) {
    parts.push(text.slice(at, start), <em key={start}>{text.slice(start, end)}</em>);
    at = end;
  }
  return [...parts, text.slice(at)];
}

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
  if (diff.way === "size") return `${typeName(diff.kind, diff.path)}　${sizes(diff)}`;
  return diff.change === "renamed" ? "内容没有变化" : "没有可显示的文字改动";
}

export function DiffView({ diff }: { diff: FileDiff }) {
  const empty = diff.hunks.length === 0 && diff.cells.length === 0;
  return (
    <div className={styles.file}>
      <Head diff={diff} />
      {empty && <div className={styles.place}>{nothingShown(diff)}</div>}
      {diff.hunks.map((h, i) => (
        <div key={i}>
          {(h.label || i > 0) && <div className={styles.place}>{h.label ?? `第 ${h.new_start} 行`}</div>}
          {h.lines.map((line, n) => (
            <div key={n} className={styles.line} data-op={line.op}>
              <i>{line.op === "-" ? "−" : line.op}</i>
              <span>{marked(line)}</span>
            </div>
          ))}
        </div>
      ))}
      {diff.cells.map((c) => (
        <div key={`${c.sheet}!${c.cell}`} className={styles.cell}>
          <b>{[c.sheet, c.cell].filter(Boolean).join(" ")}</b>
          <span>
            {c.old && <del>{c.old}</del>}
            {c.old && c.new && " → "}
            {c.new && <ins>{c.new}</ins>}
          </span>
        </div>
      ))}
      {diff.truncated && <div className={styles.place}>改动较多，只显示了一部分</div>}
    </div>
  );
}
