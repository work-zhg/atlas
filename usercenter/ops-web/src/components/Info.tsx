"use client";

import { type AppInfo, dateTime } from "@atlas/ops-ui";
import { Card, Descriptions, Tag, Typography } from "antd";

export function Info({ app }: { app: AppInfo }) {
  return (
    <Card>
      <Descriptions
        column={2}
        items={[
          { key: "code", label: "应用编码", children: <span className="ops-mono">{app.code ?? "—"}</span> },
          { key: "status", label: "状态", children: app.status === "active" ? <Tag color="success">正常</Tag> : <Tag color="error">已停用</Tag> },
          { key: "url", label: "入口地址", children: <span className="ops-mono">{app.home_url ?? "—"}</span> },
          { key: "at", label: "接入时间", children: dateTime(app.created_at) },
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
          { key: "desc", label: "描述", span: 2, children: app.description || "—" },
        ]}
      />
    </Card>
  );
}
