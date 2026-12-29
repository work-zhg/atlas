"use client";

import { errorText, PageHead, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Input, Modal } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { dt } from "@/lib/format";
import { useProject } from "@/lib/queries";
import type { ProcessDetail } from "@/lib/types";

import { ProcessStatusTag } from "./ui";

export type FlowTab = "overview" | "files" | "records";

export function FlowHeader({
  process: p,
  tab,
  version,
  nameOf,
}: {
  process: ProcessDetail;
  tab: FlowTab;
  version: number | undefined;
  nameOf: (id: string | null | undefined) => string;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const project = useProject(p.project_id);
  const [terminating, setTerminating] = useState(false);
  const [reason, setReason] = useState("");
  const template = project.data?.bindings.find((b) => b.template.id === p.template_id)?.template.name;

  const terminate = async () => {
    try {
      await api.post(`/processes/${p.id}/terminate`, { reason: reason.trim() || null });
      await qc.invalidateQueries({ queryKey: ["process", p.id] });
      setTerminating(false);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const tabs: [FlowTab, string, string][] = [
    ["overview", t("flow.overview"), `/flows/${p.id}`],
    ["files", t("common.files"), `/flows/${p.id}/space`],
    ["records", t("flow.history"), `/flows/${p.id}/trace`],
  ];
  return (
    <>
      <PageHead
        back={`/projects/${p.project_id}`}
        title={p.title}
        tags={<ProcessStatusTag status={p.status} />}
        sub={
          <span className="row" style={{ flexWrap: "wrap" }}>
            <Link href={`/projects/${p.project_id}`}>{project.data?.name ?? t("common.project")}</Link>
            <span>·</span>
            <span className="mono">{p.code}</span>
            <span>·</span>
            <span>
              {template ?? t("template.title")}
              {version ? ` v${version}` : ""}
            </span>
            <span>·</span>
            <span>
              {t("flow.startedByAt", { user: nameOf(p.started_by), time: dt(p.started_at) })}
            </span>
            {p.finished_at && (
              <>
                <span>·</span>
                <span>
                  {p.status === "completed" ? t("flow.completedAt", { time: dt(p.finished_at) }) : t("flow.terminatedAt", { time: dt(p.finished_at) })}
                </span>
              </>
            )}
          </span>
        }
        extra={
          <RowActions items={[p.can_terminate && { key: "terminate", label: t("flow.terminateTitle"), danger: true, onClick: () => setTerminating(true) }]} />
        }
      />
      <nav className="tabs" aria-label={t("flow.flow")}>
        {tabs.map(([key, label, href]) => (
          <Link key={key} href={href} aria-current={key === tab ? "page" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
      <Modal open={terminating} title={t("flow.terminateTitle")} onCancel={() => setTerminating(false)} onOk={() => void terminate()} okText={t("flow.terminate")} okButtonProps={{ danger: true }}>
        <div className="sm muted" style={{ marginBottom: 8 }}>
          {t("flow.terminateEffect")}
        </div>
        <Input.TextArea value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("flow.reasonOptional")} maxLength={200} autoSize={{ minRows: 2 }} />
      </Modal>
    </>
  );
}
