"use client";

/** 指标试算：按一个字段分组的值，一组一行，带长短条 */
import { EMPTY_TEXT } from "@/lib/charts";
import { formatValue } from "@/lib/format";
import type { NumberFormat } from "@/lib/types";

export function TrialGroups({ groups, fmt }: { groups: unknown[][]; fmt: NumberFormat }) {
  const top = Math.max(0, ...groups.map((g) => Math.abs(Number(g[1]) || 0)));
  return (
    <div style={{ maxHeight: 220, overflow: "auto" }}>
      {groups.map((g, i) => (
        <div key={i} className="rp-row rp-sm" style={{ padding: "3px 0" }}>
          <span style={{ width: 120, flex: "none" }} className="rp-ellipsis" title={g[0] == null ? undefined : String(g[0])}>
            {g[0] == null ? EMPTY_TEXT : String(g[0])}
          </span>
          <span className="rp-bar">
            <i style={{ width: `${top ? (Math.abs(Number(g[1]) || 0) / top) * 100 : 0}%` }} />
          </span>
          <b style={{ width: 110, textAlign: "right" }}>{formatValue(g[1], fmt)}</b>
        </div>
      ))}
    </div>
  );
}
