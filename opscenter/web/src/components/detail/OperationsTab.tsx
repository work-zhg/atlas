"use client";

import { api, dateTime, NO_WRITE, systemName, useSystems } from "@atlas/ops-ui";
import { DataTable, errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Descriptions, Drawer, Tag, Timeline } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { SetupReport } from "@/components/setup";
import { ACTION_LABEL, KIND_LABEL } from "@/lib/format";
import type { Operation, SetupItem } from "@/lib/types";

type Step = Operation["steps"][number];

function OperationTag({ op }: { op: Operation }) {
  if (op.status === "DONE") return <Tag color="success">{t("common.succeeded")}</Tag>;
  if (op.status === "VOID") return <Tag>{t("common.canceled")}</Tag>;
  return op.stuck ? <Tag color="warning">{t("operation.retrying")}</Tag> : <Tag color="processing">{t("common.inProgress")}</Tag>;
}

const STEP_COLOR: Record<Step["status"], string> = { DONE: "green", FAILED: "red", PENDING: "gray" };

function stepNote(s: Step): string {
  if (s.status === "DONE") return dateTime(s.finished_at);
  if (s.status === "FAILED") return t("operation.attempts", { count: s.attempts, time: dateTime(s.next_attempt_at) });
  return s.attempts ? t("common.inProgress") : t("operation.waiting");
}

export function OperationsTab({ ops, admin, items }: { ops: Operation[]; admin: boolean; items?: SetupItem[] }) {
  const [shown, setShown] = useState<string | null>(null);
  const op = ops.find((o) => o.id === shown);
  return (
    <>
      <DataTable<Operation>
        rowKey="id"
        dataSource={ops}
        empty={t("audit.none")}
        onOpen={(o) => setShown(o.id)}
        columns={[
          { title: t("common.actions"), minWidth: 140, render: (_, o) => <b>{KIND_LABEL[o.kind]}</b> },
          { title: t("audit.actor"), width: 140, render: (_, o) => o.requested_by ?? "—" },
          { title: t("operation.startedAt"), width: 190, render: (_, o) => dateTime(o.created_at) },
          { title: t("audit.finishedAt"), width: 190, render: (_, o) => dateTime(o.finished_at) },
          { title: t("common.result"), width: 100, render: (_, o) => <OperationTag op={o} /> },
        ]}
      />
      {op && <OperationDrawer op={op} admin={admin} items={items} onClose={() => setShown(null)} />}
    </>
  );
}

function OperationDrawer({ op, admin, items, onClose }: { op: Operation; admin: boolean; items?: SetupItem[]; onClose: () => void }) {
  const { data: systems } = useSystems();
  const retry = useRetry();
  return (
    <Drawer
      open
      width={560}
      title={
        <>
          {KIND_LABEL[op.kind]} <OperationTag op={op} />
        </>
      }
      onClose={onClose}
      extra={
        op.status === "RUNNING" &&
        op.stuck && (
          <Button disabled={!admin} title={admin ? undefined : NO_WRITE} onClick={() => void retry(op)}>
            {t("common.retry")}
          </Button>
        )
      }
    >
      <Descriptions
        size="small"
        column={1}
        style={{ marginBottom: 20 }}
        items={[
          { key: "by", label: t("audit.actor"), children: op.requested_by ?? "—" },
          { key: "at", label: t("operation.startedAt"), children: dateTime(op.created_at) },
          ...(op.reason ? [{ key: "why", label: t("common.reason"), children: op.reason }] : []),
        ]}
      />
      <Timeline
        items={op.steps.map((s) => ({
          key: s.id,
          color: STEP_COLOR[s.status],
          children: (
            <>
              <b>{systemName(systems, s.system)}</b> {ACTION_LABEL[s.action]}
              <div className="ops-sub">{stepNote(s)}</div>
              {s.last_error && s.status !== "DONE" && <div className="ops-bad">{s.last_error}</div>}
              {s.action === "CREATE" && <SetupReport result={s.result} items={items?.filter((i) => i.system === s.system)} />}
            </>
          ),
        }))}
      />
    </Drawer>
  );
}

export function useRetry() {
  const qc = useQueryClient();
  const { message } = App.useApp();
  return async (op: Operation) => {
    try {
      await api.post(`/operations/${op.id}/retry`);
      message.success(t("operation.retryStarted"));
      await qc.invalidateQueries({ queryKey: ["tenant", op.tenant_id] });
    } catch (e) {
      message.error(errorText(e));
    }
  };
}
