"use client";

import { Icon, type IconName } from "@atlas/ui";
import { Input, Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { OP_ORDER, OP_TEXT, VSTATE } from "@/lib/format";
import type { Op, VersionState } from "@/lib/types";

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
