"use client";

import { errorText, Rich } from "@atlas/ui";
import { Alert, Card, Progress, Skeleton, Tooltip } from "antd";
import Link from "next/link";

import { t } from "@/i18n";
import { useKbCapacity, useTenantSettings } from "@/api/tenant-settings";
import { formatBytes } from "@/features/files/format";

interface Row {
  label: string;
  used: number;
  quota: number | null;
  perPerson?: number;
  fmt: (n: number) => string;
  hint: string;
}

const count = (n: number) => String(n);

function Meter({ row }: { row: Row }) {
  const pct = row.quota ? Math.min(100, Math.round((row.used / row.quota) * 100)) : 0;
  const over = row.quota !== null && row.perPerson !== undefined && row.perPerson > row.quota;
  return (
    <div style={{ padding: "12px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
        <Tooltip title={row.hint}>
          <span style={{ fontWeight: 600 }}>{row.label}</span>
        </Tooltip>
        <span style={{ marginLeft: "auto", fontVariantNumeric: "tabular-nums" }}>
          {row.fmt(row.used)} / {row.quota === null ? t("common.unlimited") : row.fmt(row.quota)}
        </span>
      </div>
      {row.quota !== null && (
        <Progress
          percent={pct}
          size="small"
          showInfo={false}
          status={pct >= 100 ? "exception" : pct >= 80 ? "active" : "normal"}
        />
      )}
      {row.perPerson !== undefined && (
        <div style={{ fontSize: 12.5, color: over ? "var(--warning)" : "var(--fg-3)", marginTop: 2 }}>
          {t("capacity.perPerson", { limit: row.perPerson === 0 ? t("common.unlimited") : row.fmt(row.perPerson) })}
          {over && t("capacity.overQuota")}
        </div>
      )}
    </div>
  );
}

export function CapacityCard() {
  const q = useTenantSettings();
  const kb = useKbCapacity();
  const data = q.data;

  return (
    <Card>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 16, marginBottom: 4 }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontWeight: 600 }}>{t("capacity.title")}</div>
          <div style={{ fontSize: 13, color: "var(--fg-3)", marginTop: 2 }}>
            <Rich>{t.rich("capacity.hint", { a: (said) => <Link href="/settings/configs">{said}</Link> })}</Rich>
          </div>
        </div>
      </div>
      {q.error && <Alert type="error" showIcon message={errorText(q.error, t("capacity.loadFailed"))} />}
      {q.isPending && <Skeleton active paragraph={{ rows: 3 }} />}
      {data && (
        <>
          <Meter
            row={{
              label: t("capacity.runningTasks"),
              used: data.usage.running_runs,
              quota: data.quota.running_runs,
              perPerson: data.per_person.running_runs,
              fmt: count,
              hint: t("capacity.runningTasksHint"),
            }}
          />
          <Meter
            row={{
              label: t("capacity.sandboxes"),
              used: data.usage.sandboxes,
              quota: data.quota.sandboxes,
              perPerson: data.per_person.sandboxes,
              fmt: count,
              hint: t("capacity.sandboxesHint"),
            }}
          />
          <Meter
            row={{
              label: t("capacity.workspace"),
              used: data.usage.storage_bytes,
              quota: data.quota.storage_bytes,
              perPerson: data.per_person.storage_bytes,
              fmt: formatBytes,
              hint: t("capacity.workspaceHint"),
            }}
          />
          {kb.data && (
            <Meter
              row={{
                label: t("capacity.knowledge"),
                used: kb.data.used_bytes,
                quota: kb.data.quota_bytes,
                fmt: formatBytes,
                hint: t("capacity.knowledgeHint"),
              }}
            />
          )}
          {data.quota.is_default && (
            <div style={{ fontSize: 12.5, color: "var(--fg-3)", marginTop: 8 }}>{t("capacity.platformDefault")}</div>
          )}
        </>
      )}
    </Card>
  );
}
