"use client";

import { type AppInfo, dateTime } from "@atlas/ops-ui";
import { Card, Descriptions, Tag, Typography } from "antd";

import { t } from "@/i18n";

export function Info({ app }: { app: AppInfo }) {
  return (
    <Card>
      <Descriptions
        column={2}
        items={[
          { key: "code", label: t("app.code"), children: <span className="ops-mono">{app.code ?? "—"}</span> },
          { key: "status", label: t("common.status"), children: app.status === "active" ? <Tag color="success">{t("common.normal")}</Tag> : <Tag color="error">{t("common.disabled")}</Tag> },
          { key: "url", label: t("app.homeUrl"), children: <span className="ops-mono">{app.home_url ?? "—"}</span> },
          { key: "at", label: t("app.connectedAt"), children: dateTime(app.created_at) },
          {
            key: "key",
            label: "App Key",
            children: app.app_key ? (
              <Typography.Text copyable className="ops-mono">
                {app.app_key}
              </Typography.Text>
            ) : (
              "—"
            ),
          },
          { key: "secret", label: "App Secret", children: <span className="ops-mono">{app.secret_tail ? `••••••••${app.secret_tail}` : "—"}</span> },
          { key: "desc", label: t("common.description"), span: 2, children: app.description || "—" },
        ]}
      />
    </Card>
  );
}
