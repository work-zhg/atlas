"use client";

import { dateTime } from "@atlas/ops-ui";
import { THINKING_LABEL } from "@atlas/model-params-ui";
import { type RowAction, RowActions } from "@atlas/ui";
import { Alert, Descriptions, Drawer, Tag } from "antd";

import { t } from "@/i18n";
import type { OpsMarketModel } from "@/lib/types";

import { ConnectionTag, limitText, StatusTag, typeText } from "./tags";

function abilities({ caps }: OpsMarketModel): string[] {
  if (!caps.interfaces.includes("chat")) return [];
  return [
    caps.tools && t("form.toolCalling"),
    caps.vision && t("form.vision"),
    caps.thinking !== "none" && t("view.thinking", { thinking: THINKING_LABEL[caps.thinking] }),
  ].filter((t): t is string => !!t);
}

export function ModelView({ model: m, provider, actions, onClose }: { model: OpsMarketModel; provider: string; actions: (RowAction | false)[]; onClose: () => void }) {
  const u = m.upstream;
  return (
    <Drawer open width={640} title={m.display_name} onClose={onClose} extra={<RowActions items={actions} />}>
      {u.check_error && <Alert type="error" showIcon style={{ marginBottom: 16 }} message={u.check_error} />}
      <Descriptions
        column={1}
        items={[
          {
            key: "status",
            label: t("common.status"),
            children: (
              <span className="ops-tags">
                <StatusTag status={m.status} />
                {m.delist_reason}
              </span>
            ),
          },
          { key: "id", label: t("form.modelId"), children: <span className="ops-mono">{m.name}</span> },
          { key: "type", label: t("common.type"), children: typeText(m) },
          { key: "caps", label: t("form.capabilities"), children: abilities(m).length ? abilities(m).map((a) => <Tag key={a}>{a}</Tag>) : "—" },
          { key: "context", label: t("form.contextLength"), children: m.caps.context_window?.toLocaleString() ?? "—" },
          { key: "output", label: t("form.maxOutput"), children: m.caps.max_output?.toLocaleString() ?? "—" },
          { key: "limit", label: t("view.limits"), children: limitText(m.limit) },
          { key: "desc", label: t("common.description"), children: m.description || "—" },
        ]}
      />
      <div className="ops-section" style={{ marginTop: 16 }}>
        {t("form.upstream")}
      </div>
      <Descriptions
        column={1}
        items={[
          { key: "provider", label: t("model.vendor"), children: provider },
          { key: "model", label: t("form.upstreamModel"), children: <span className="ops-mono">{u.upstream_model}</span> },
          {
            key: "endpoint",
            label: t("form.baseUrl"),
            children: (
              <div>
                {Object.entries(u.endpoints).map(([format, url]) => (
                  <div key={format} className="ops-mono">
                    {t("view.endpoint", { url: url || "—", format })}
                  </div>
                ))}
              </div>
            ),
          },
          { key: "secret", label: "API Key", children: <span className="ops-mono">{u.secret_masked ?? t("common.notConfigured")}</span> },
          { key: "egress", label: t("form.egress"), children: u.egress === "proxy" ? t("form.proxy") : t("form.direct") },
          {
            key: "check",
            label: t("market.connection"),
            children: (
              <>
                <ConnectionTag upstream={u} />
                {u.checked_at && dateTime(u.checked_at)}
              </>
            ),
          },
        ]}
      />
    </Drawer>
  );
}
