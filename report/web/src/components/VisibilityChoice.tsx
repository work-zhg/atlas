"use client";

/** 新建数据集时选谁能看 */
import { Radio } from "antd";

import type { Visibility } from "@/lib/types";

export function VisibilityChoice({ value, onChange }: { value: Visibility; onChange: (v: Visibility) => void }) {
  return (
    <Radio.Group value={value} onChange={(e) => onChange(e.target.value)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <Radio value="private">
        <b>私有</b>
        <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>仅被授权的人可查看数据</span>
      </Radio>
      <Radio value="public">
        <b>公开</b>
        <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>所有人可查看数据</span>
      </Radio>
    </Radio.Group>
  );
}
