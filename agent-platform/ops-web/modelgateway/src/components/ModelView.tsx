"use client";

import { dateTime } from "@atlas/ops-ui";
import { THINKING_LABEL } from "@atlas/model-params-ui";
import { type RowAction, RowActions } from "@atlas/ui";
import { Alert, Descriptions, Drawer, Tag } from "antd";

import type { OpsMarketModel } from "@/lib/types";

import { ConnectionTag, limitText, StatusTag, typeText } from "./tags";

function abilities({ caps }: OpsMarketModel): string[] {
  if (!caps.interfaces.includes("chat")) return [];
  return [
    caps.tools && "工具调用",
    caps.vision && "图片理解",
    caps.thinking !== "none" && `深度思考（${THINKING_LABEL[caps.thinking]}）`,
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
            label: "状态",
            children: (
              <span className="ops-tags">
                <StatusTag status={m.status} />
                {m.delist_reason}
              </span>
            ),
          },
          { key: "id", label: "模型 ID", children: <span className="ops-mono">{m.name}</span> },
          { key: "type", label: "类型", children: typeText(m) },
          { key: "caps", label: "能力", children: abilities(m).length ? abilities(m).map((a) => <Tag key={a}>{a}</Tag>) : "—" },
          { key: "context", label: "上下文长度", children: m.caps.context_window?.toLocaleString() ?? "—" },
          { key: "output", label: "最大输出长度", children: m.caps.max_output?.toLocaleString() ?? "—" },
          { key: "limit", label: "调用限制（单企业）", children: limitText(m.limit) },
          { key: "desc", label: "描述", children: m.description || "—" },
        ]}
      />
      <div className="ops-section" style={{ marginTop: 16 }}>
        上游服务
      </div>
      <Descriptions
        column={1}
        items={[
          { key: "provider", label: "供应商", children: provider },
          { key: "model", label: "上游模型", children: <span className="ops-mono">{u.upstream_model}</span> },
          {
            key: "endpoint",
            label: "接口地址",
            children: (
              <div>
                {Object.entries(u.endpoints).map(([format, url]) => (
                  <div key={format} className="ops-mono">
                    {url || "—"}（{format}）
                  </div>
                ))}
              </div>
            ),
          },
          { key: "secret", label: "API Key", children: <span className="ops-mono">{u.secret_masked ?? "未配置"}</span> },
          { key: "egress", label: "网络出口", children: u.egress === "proxy" ? "代理" : "直连" },
          {
            key: "check",
            label: "连接",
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
