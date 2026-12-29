"use client";

import { Icon } from "@atlas/ui";
import { Alert, Button, Tag, Typography } from "antd";
import { useState } from "react";

import { t } from "./i18n";
import { bytes, limit } from "./format";
import type { Quota } from "./types";

export function AppIcon({ app, size = 36 }: { app: { icon: string | null; name: string }; size?: number }) {
  return (
    <span className="ops-sq" style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), fontSize: Math.round(size * 0.5) }} aria-hidden>
      {app.icon || app.name.slice(0, 1)}
    </span>
  );
}

export const QUOTA_LABEL: Record<keyof Quota, string> = { running_runs: t("quota.runningRuns"), sandboxes: t("quota.sandboxes"), storage_bytes: t("quota.storage") };
export const quotaFields = (quota: Quota) => Object.keys(quota) as (keyof Quota)[];
export const quotaText = (field: keyof Quota, v: number | null | undefined) => (field === "storage_bytes" ? bytes(v) : limit(v));

export function ResultTag({ result }: { result: string | null }) {
  if (result === "OK") return <Tag color="success">{t("common.succeeded")}</Tag>;
  if (result === "FAILED") return <Tag color="error">{t("common.failed")}</Tag>;
  return <Tag color="processing">{t("common.inProgress")}</Tag>;
}

export function OnceBox({ rows, warn = t("once.warning") }: { rows: [string, string][]; warn?: string }) {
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
            <Typography.Text copyable={{ text: v, tooltips: [t("once.copyOne", { name: k }), t("common.copied")] }} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function CopyAll({ rows }: { rows: [string, string][] }) {
  const [done, setDone] = useState(false);
  const text = rows.map(([k, v]) => t("once.line", { name: k, value: v })).join("\n");
  return (
    <Button icon={<Icon name={done ? "check" : "copy"} size={14} />} onClick={() => void navigator.clipboard.writeText(text).then(() => setDone(true))}>
      {done ? t("common.copied") : t("once.copyAll")}
    </Button>
  );
}

export const NO_WRITE = t("common.noEditAccess");
export const NO_OWNER = t("access.ownerOnly");
