"use client";

/** 各运营应用共用的小件：方形图标、报错、用量条、只显示一次的凭据。
 *  样子与 Atlas、用户中心同一套（agent-platform/doc/prototype/opscenter.html）。 */
import { colorOf, errorText, Icon, type IconName } from "@atlas/ui";
import { Alert, Button, Tag, Typography } from "antd";
import { useState, type ReactNode } from "react";

import { bytes, limit } from "./format";
import type { Quota } from "./types";

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert type="error" showIcon message={errorText(error)} style={{ marginBottom: 16 }} />;
}

/** 方形图标：租户、系统、技能等 */
export function SquareIcon({ icon, size = 36, color }: { icon: IconName; size?: number; color?: string }) {
  return (
    <span
      className="ops-sq"
      style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), ...(color ? { background: `${color}1a`, color } : {}) }}
      aria-hidden
    >
      <Icon name={icon} size={Math.round(size * 0.52)} />
    </span>
  );
}

/** 应用：方形底 + 应用自己的图标（emoji 是应用接入时填的数据） */
export function AppIcon({ app, size = 36 }: { app: { icon: string | null; name: string }; size?: number }) {
  return (
    <span className="ops-sq" style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), fontSize: Math.round(size * 0.5) }} aria-hidden>
      {app.icon || app.name.slice(0, 1)}
    </span>
  );
}

/** 各系统的标识（登记的系统编码 → 图标、颜色）；没登记样子的用通用的「系统」 */
const SYSTEM_LOOK: Record<string, { icon: IconName; color: string }> = {
  usercenter: { icon: "users", color: "#6366f1" },
  atlas: { icon: "spark", color: "#4f46e5" },
  knowledge: { icon: "book", color: "#0ea5e9" },
  skill: { icon: "zap", color: "#f59e0b" },
  mcpgateway: { icon: "plug", color: "#10b981" },
  modelgateway: { icon: "layers", color: "#8b5cf6" },
  memory: { icon: "brain", color: "#ec4899" },
  dataplatform: { icon: "database", color: "#0f766e" },
};
export function SystemIcon({ code, size = 28 }: { code: string; size?: number }) {
  const look = SYSTEM_LOOK[code] ?? { icon: "server", color: colorOf(code) };
  return <SquareIcon icon={look.icon} color={look.color} size={size} />;
}

export const QUOTA_LABEL: Record<keyof Quota, string> = { running_runs: "同时运行的对话", sandboxes: "沙箱", storage_bytes: "存储" };
/** 这个系统的份额有哪几项 */
export const quotaFields = (quota: Quota) => Object.keys(quota) as (keyof Quota)[];
export const quotaText = (field: keyof Quota, v: number | null | undefined) => (field === "storage_bytes" ? bytes(v) : limit(v));

/** 用量 / 份额：一行文字 + 进度条 */
export function UsageBar({ label, field, used, cap }: { label: ReactNode; field: keyof Quota; used: number; cap: number | null | undefined }) {
  const p = cap ? Math.min(100, Math.round((used * 100) / cap)) : 0;
  return (
    <div className="ops-ubar">
      <div className="ops-row">
        <span>{label}</span>
        <span className="ops-grow" />
        <span className="ops-nw">
          <b>{quotaText(field, used)}</b>
          <span className="ops-muted"> / {quotaText(field, cap)}</span>
        </span>
      </div>
      <div className="track">
        <i data-warn={p >= 90} style={{ width: `${cap ? p : 0}%` }} />
      </div>
    </div>
  );
}

export function ResultTag({ result }: { result: string | null }) {
  if (result === "OK") return <Tag color="success">成功</Tag>;
  if (result === "FAILED") return <Tag color="error">失败</Tag>;
  return <Tag color="processing">进行中</Tag>;
}

/**
 * 临时密码 / 新凭据：只显示这一次。每行可复制，「复制全部」一次带走整段（开通租户时直接发给企业管理员）。
 */
export function OnceBox({ rows, warn }: { rows: [string, string][]; warn: string }) {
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

/** 兼容旧用法：只有一项凭据 */
export function OneTimeSecret({ label, value }: { label: string; value: string }) {
  return <OnceBox rows={[[label, value]]} warn={`${label}只显示这一次，关掉就再也看不到`} />;
}

/** 级别不够时按钮置灰的提示（不隐藏：让人知道有这个操作、去找系统租户的管理员要权限） */
export const OBSERVER_TIP = "你在这个模块只能查看；要改请找系统租户的管理员在用户中心授「读写」";
export const OWNER_TIP = "这个操作不可恢复，要这个模块的 Owner 权限";
