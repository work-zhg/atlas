"use client";

import { Form, Input, Tag } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { OP_ORDER, OP_TEXT, VSTATE } from "@/lib/format";
import type { Op, VersionState } from "@/lib/types";

export function VersionTag({ state }: { state: VersionState }) {
  return <Tag color={VSTATE[state].color}>{VSTATE[state].text}</Tag>;
}

export function Tags({ children }: { children: ReactNode }) {
  return <span className="ops-tags">{children}</span>;
}

export function OpTags({ ops }: { ops: Op[] }) {
  return (
    <Tags>
      {OP_ORDER.filter((o) => ops.includes(o)).map((o) => (
        <Tag key={o}>{OP_TEXT[o]}</Tag>
      ))}
    </Tags>
  );
}

export function Callers({ codes }: { codes: string[] }) {
  if (!codes.length) return <span className="ops-muted">—</span>;
  return (
    <Tags>
      {codes.map((c) => (
        <Tag key={c}>{c}</Tag>
      ))}
    </Tags>
  );
}

export function ConfirmInput({ code, onChange }: { code: string; onChange: (ok: boolean) => void }) {
  return (
    <Form layout="vertical" component="div">
      <Form.Item label={t("confirm.typeCode", { code })} style={{ margin: "14px 0 0" }}>
        <Input className="ops-mono" placeholder={code} aria-label={t("confirm.code")} onChange={(e) => onChange(e.target.value.trim() === code)} />
      </Form.Item>
    </Form>
  );
}
