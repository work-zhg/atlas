"use client";

import { capacityOps, type Quota, QUOTA_LABEL, quotaFields, QuotaModal, quotaText, type SystemInfo, useAccess } from "@atlas/ops-ui";
import { DataTable, errorText, NameCell, PageHead } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Skeleton, Tag } from "antd";
import { type ReactNode, useState } from "react";

import { AgentDrawer } from "@/components/template/AgentDrawer";
import { useCan, useGeneralAgent, useMcp, useModels, useSkills } from "@/components/template/api";
import { McpDrawer } from "@/components/template/McpDrawer";
import { ModelsDrawer } from "@/components/template/ModelsDrawer";
import { SkillsDrawer } from "@/components/template/SkillsDrawer";
import { useDefaultQuotas } from "@/lib/hooks";

type Open = "models" | "skills" | "mcp" | "agent" | SystemInfo;

interface Row {
  key: string;
  name: string;
  open: Open;
  write: boolean;
  value: ReactNode;
}

function current(q: { error: unknown; isLoading: boolean }, items: string[] | undefined): ReactNode {
  if (q.isLoading) return <Skeleton.Button active size="small" />;
  if (!items) return <span className="ops-bad">加载失败：{errorText(q.error)}</span>;
  return items.length ? (
    <span className="ops-tags">
      {items.map((i) => (
        <Tag key={i}>{i}</Tag>
      ))}
    </span>
  ) : (
    "未配置"
  );
}

export default function TemplatePage() {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const acc = useAccess();
  const canModel = useCan("modelgateway");
  const canAgent = useCan("atlas");
  const models = useModels(canModel.read);
  const skills = useSkills(canAgent.read);
  const mcp = useMcp(canAgent.read);
  const agent = useGeneralAgent(canAgent.read);
  const quotas = useDefaultQuotas();
  const [open, setOpen] = useState<Open | null>(null);
  const close = () => setOpen(null);

  const rows: Row[] = [
    ...(canModel.read
      ? [
          {
            key: "models",
            name: "默认模型",
            open: "models" as const,
            write: canModel.write,
            value: current(models, models.data?.filter((m) => m.default_adopt && m.status === "listed").map((m) => m.display_name)),
          },
        ]
      : []),
    ...(canAgent.read
      ? [
          { key: "skills", name: "默认技能", open: "skills" as const, write: canAgent.write, value: current(skills, skills.data?.skills) },
          { key: "mcp", name: "默认 MCP 服务", open: "mcp" as const, write: canAgent.write, value: current(mcp, mcp.data?.services.map((s) => s.display_name || s.name)) },
          { key: "agent", name: "默认智能体", open: "agent" as const, write: canAgent.write, value: current(agent, agent.data && [agent.data.template.name]) },
        ]
      : []),
    ...quotas.systems
      .filter((s) => acc.read(s.module))
      .map((s) => {
        const quota = quotas.data?.[s.code];
        return {
          key: `quota.${s.code}`,
          name: `默认配额（${s.name}）`,
          open: s,
          write: acc.write(s.module),
          value: current(quotas, quota && quotaFields(quota).map((f) => `${QUOTA_LABEL[f]} ${quotaText(f, quota[f])}`)),
        };
      }),
  ];

  async function saveQuota(system: SystemInfo, body: Quota) {
    try {
      await capacityOps(system.code).put("/quotas/default", body);
      await qc.invalidateQueries({ queryKey: ["quota-defaults"] });
      await qc.invalidateQueries({ queryKey: ["usage", system.code] });
      message.success("已保存，对使用默认配额的企业生效");
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  }

  return (
    <>
      <PageHead title="开通模板" />
      <DataTable<Row>
        rowKey="key"
        dataSource={rows}
        empty="无可查看的配置项"
        onOpen={(r) => {
          if (typeof r.open === "string" || quotas.data) setOpen(r.open);
        }}
        columns={[
          { title: "配置项", width: 220, render: (_, r) => <NameCell name={r.name} /> },
          { title: "当前配置", minWidth: 320, dataIndex: "value" },
          { title: "操作", width: 90, render: (_, r) => <a onClick={() => (typeof r.open === "string" || quotas.data) && setOpen(r.open)}>{r.write ? "编辑" : "查看"}</a> },
        ]}
      />
      {open === "models" && <ModelsDrawer onClose={close} />}
      {open === "skills" && skills.data && <SkillsDrawer current={skills.data.skills} onClose={close} />}
      {open === "mcp" && <McpDrawer onClose={close} />}
      {open === "agent" && <AgentDrawer onClose={close} />}
      {open && typeof open !== "string" && (
        <QuotaModal
          title={`默认配额：${open.name}`}
          quota={quotas.data?.[open.code] ?? {}}
          readOnly={!acc.write(open.module)}
          onSave={(body) => saveQuota(open, body)}
          onClose={close}
        />
      )}
    </>
  );
}
