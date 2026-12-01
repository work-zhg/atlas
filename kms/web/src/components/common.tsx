"use client";

/** kms-ui 各页共用的小件：页头、错误、方形图标、头像、版本状态、操作标签、调用方标签、确认输入。
 *  样子对着原型 agent-platform/doc/prototype/kms.html。 */
import { Alert, Input, Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { ApiError } from "@/lib/api";
import { OP_ORDER, OP_TEXT, VSTATE } from "@/lib/format";
import type { Op, VersionState } from "@/lib/types";

import { Icon, type IconName } from "./Icon";

export function PageHead({ title, sub, extra }: { title: ReactNode; sub?: ReactNode; extra?: ReactNode }) {
  return (
    <div className="kms-page-head">
      <div className="kms-grow">
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      {extra}
    </div>
  );
}

export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message;
  return String(e);
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert type="error" showIcon message={errorText(error)} style={{ marginBottom: 16 }} />;
}

/** 方形图标（密钥、指标卡） */
export function Sq({ icon, color = "#0f766e", size = 36 }: { icon: IconName; color?: string; size?: number }) {
  return (
    <span
      className="kms-sq"
      style={{ width: size, height: size, background: `${color}1a`, color, borderRadius: Math.round(size * 0.28) }}
    >
      <Icon name={icon} size={Math.round(size * 0.5)} />
    </span>
  );
}

const COLORS = ["#6366f1", "#0ea5e9", "#f59e0b", "#10b981", "#ec4899", "#8b5cf6", "#14b8a6", "#ef4444"];
const colorOf = (s: string) => COLORS[[...s].reduce((a, c) => a + c.charCodeAt(0), 0) % COLORS.length]!;

/** 人：圆形头像，中文名取最后一个字 */
export function Avatar({ name, size = 22 }: { name: string; size?: number }) {
  return (
    <span
      className="kms-avatar"
      style={{ width: size, height: size, fontSize: Math.round(size * 0.46), background: colorOf(name) }}
      aria-hidden
    >
      {/^[\x00-\x7f]+$/.test(name) ? name.slice(0, 1).toUpperCase() : name.slice(-1)}
    </span>
  );
}

export function VersionTag({ state }: { state: VersionState }) {
  return <Tag color={VSTATE[state].color}>{VSTATE[state].text}</Tag>;
}

export function OpTags({ ops }: { ops: Op[] }) {
  return (
    <>
      {OP_ORDER.filter((o) => ops.includes(o)).map((o) => (
        <span key={o} className="kms-optag" data-op={o}>
          {OP_TEXT[o]}
        </span>
      ))}
    </>
  );
}

export function CallerChip({ code, danger }: { code: string; danger?: boolean }) {
  return (
    <Tag className="kms-mono" color={danger ? "error" : undefined} style={{ marginInlineEnd: 4 }}>
      {code}
    </Tag>
  );
}

export function Mono({ children }: { children: ReactNode }) {
  return <span className="kms-mono">{children}</span>;
}

/** 不可恢复的操作：输入密钥编码确认 */
export function ConfirmInput({ code, value, onChange }: { code: string; value: string; onChange: (v: string) => void }) {
  return (
    <div style={{ marginTop: 14 }}>
      <div className="kms-label">
        输入 <span className="kms-mono">{code}</span> 确认
      </div>
      <Input className="kms-mono" value={value} placeholder={code} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

/** 一句提示（绿：可以做；黄：要当心；红：有问题） */
export function Hint({ tone, children }: { tone: "ok" | "warn" | "bad"; children: ReactNode }) {
  const icon: IconName = tone === "ok" ? "checkCircle" : tone === "bad" ? "alert" : "alert";
  return (
    <div className="kms-hint" data-tone={tone}>
      <Icon name={icon} size={14} />
      <span>{children}</span>
    </div>
  );
}

export function TipButton({ title, children }: { title?: string; children: ReactNode }) {
  return title ? (
    <Tooltip title={title}>
      <span>{children}</span>
    </Tooltip>
  ) : (
    <>{children}</>
  );
}
