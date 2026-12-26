"use client";

import { Icon } from "@atlas/ui";
import { Alert, Button, Tag, Typography } from "antd";
import { useState } from "react";

import { bytes, limit } from "./format";
import type { Quota } from "./types";

export function AppIcon({ app, size = 36 }: { app: { icon: string | null; name: string }; size?: number }) {
  return (
    <span className="ops-sq" style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), fontSize: Math.round(size * 0.5) }} aria-hidden>
      {app.icon || app.name.slice(0, 1)}
    </span>
  );
}

export const QUOTA_LABEL: Record<keyof Quota, string> = { running_runs: "并发对话", sandboxes: "沙箱", storage_bytes: "存储空间" };
export const quotaFields = (quota: Quota) => Object.keys(quota) as (keyof Quota)[];
export const quotaText = (field: keyof Quota, v: number | null | undefined) => (field === "storage_bytes" ? bytes(v) : limit(v));

export function ResultTag({ result }: { result: string | null }) {
  if (result === "OK") return <Tag color="success">成功</Tag>;
  if (result === "FAILED") return <Tag color="error">失败</Tag>;
  return <Tag color="processing">进行中</Tag>;
}

export function OnceBox({ rows, warn = "关闭后无法再次查看" }: { rows: [string, string][]; warn?: string }) {
  return (
    <div>
      <Alert type="warning" showIcon message={warn} style={{ marginBottom: 10 }} />
      <div className="ops-once">
        {rows.map(([k, v]) => (
          <div key={k} className="ops-once-row">
            <span className="ops-muted">{k}</span>
            <Typography.Text className="ops-mono" style={{ wordBreak: "break-all" }}>
              {v}
            </Typography.Text>
            <Typography.Text copyable={{ text: v, tooltips: [`复制${k}`, "已复制"] }} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function CopyAll({ rows }: { rows: [string, string][] }) {
  const [done, setDone] = useState(false);
  const text = rows.map(([k, v]) => `${k}：${v}`).join("\n");
  return (
    <Button icon={<Icon name={done ? "check" : "copy"} size={14} />} onClick={() => void navigator.clipboard.writeText(text).then(() => setDone(true))}>
      {done ? "已复制" : "复制全部"}
    </Button>
  );
}

export const NO_WRITE = "无编辑权限";
export const NO_OWNER = "需要 Owner 权限";
