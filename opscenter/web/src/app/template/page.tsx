"use client";

import { capacityOps, type Quota, QUOTA_LABEL, quotaFields, QuotaModal, quotaText, type SystemInfo, useAccess } from "@atlas/ops-ui";
import { DataTable, errorText, NameCell, PageHead, Rich } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Skeleton, Tag } from "antd";
import { type ReactNode, useState } from "react";

import { t } from "@/i18n";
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
  if (!items) return <span className="ops-bad"><Rich>{t.rich("common.loadFailedBecause", { error: errorText(q.error) })}</Rich></span>;
  return items.length ? (
    <span className="ops-tags">
      {items.map((i) => (
        <Tag key={i}>{i}</Tag>
      ))}
    </span>
  ) : (
    t("common.notConfigured")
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
            name: t("template.models"),
            open: "models" as const,
            write: canModel.write,
            value: current(models, models.data?.filter((m) => m.default_adopt && m.status === "listed").map((m) => m.display_name)),
          },
        ]
      : []),
    ...(canAgent.read
      ? [
          { key: "skills", name: t("template.skills"), open: "skills" as const, write: canAgent.write, value: current(skills, skills.data?.skills) },
          { key: "mcp", name: t("template.mcp"), open: "mcp" as const, write: canAgent.write, value: current(mcp, mcp.data?.services.map((s) => s.display_name || s.name)) },
          { key: "agent", name: t("template.agents"), open: "agent" as const, write: canAgent.write, value: current(agent, agent.data && [agent.data.template.name]) },
        ]
      : []),
    ...quotas.systems
      .filter((s) => acc.read(s.module))
      .map((s) => {
        const quota = quotas.data?.[s.code];
        return {
          key: `quota.${s.code}`,
          name: t("template.quotaOf", { name: s.name }),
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
      message.success(t("template.quotaSaved"));
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  }

  return (
    <>
      <PageHead title={t("template.title")} />
      <DataTable<Row>
        rowKey="key"
        dataSource={rows}
        empty={t("template.nothing")}
        onOpen={(r) => {
          if (typeof r.open === "string" || quotas.data) setOpen(r.open);
        }}
        columns={[
          { title: t("template.item"), width: 220, render: (_, r) => <NameCell name={r.name} /> },
          { title: t("template.current"), minWidth: 320, dataIndex: "value" },
          { title: t("common.actions"), width: 90, render: (_, r) => <a onClick={() => (typeof r.open === "string" || quotas.data) && setOpen(r.open)}>{r.write ? t("common.edit") : t("common.view")}</a> },
        ]}
      />
      {open === "models" && <ModelsDrawer onClose={close} />}
      {open === "skills" && skills.data && <SkillsDrawer current={skills.data.skills} onClose={close} />}
      {open === "mcp" && <McpDrawer onClose={close} />}
      {open === "agent" && <AgentDrawer onClose={close} />}
      {open && typeof open !== "string" && (
        <QuotaModal
          title={t("template.quotaTitle", { name: open.name })}
          quota={quotas.data?.[open.code] ?? {}}
          readOnly={!acc.write(open.module)}
          onSave={(body) => saveQuota(open, body)}
          onClose={close}
        />
      )}
    </>
  );
}
