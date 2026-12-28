"use client";

import { api, dateTime, NO_WRITE, systemName, useSystems } from "@atlas/ops-ui";
import { DataTable, errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Descriptions, Drawer, Tag, Timeline } from "antd";
import { useState } from "react";

import { SetupReport } from "@/components/setup";
import { ACTION_LABEL, KIND_LABEL } from "@/lib/format";
import type { Operation, SetupItem } from "@/lib/types";

type Step = Operation["steps"][number];

function OperationTag({ op }: { op: Operation }) {
  if (op.status === "DONE") return <Tag color="success">成功</Tag>;
  if (op.status === "VOID") return <Tag>已取消</Tag>;
  return op.stuck ? <Tag color="warning">重试中</Tag> : <Tag color="processing">进行中</Tag>;
}

const STEP_COLOR: Record<Step["status"], string> = { DONE: "green", FAILED: "red", PENDING: "gray" };

function stepNote(s: Step): string {
  if (s.status === "DONE") return dateTime(s.finished_at);
  if (s.status === "FAILED") return `第 ${s.attempts} 次未成功，将于 ${dateTime(s.next_attempt_at)} 自动重试`;
  return s.attempts ? "进行中" : "等待执行";
}

export function OperationsTab({ ops, admin, items }: { ops: Operation[]; admin: boolean; items?: SetupItem[] }) {
  const [shown, setShown] = useState<string | null>(null);
  const op = ops.find((o) => o.id === shown);
  return (
    <>
      <DataTable<Operation>
        rowKey="id"
        dataSource={ops}
        empty="暂无操作记录"
        onOpen={(o) => setShown(o.id)}
        columns={[
          { title: "操作", minWidth: 140, render: (_, o) => <b>{KIND_LABEL[o.kind]}</b> },
          { title: "操作人", width: 140, render: (_, o) => o.requested_by ?? "—" },
          { title: "开始时间", width: 190, render: (_, o) => dateTime(o.created_at) },
          { title: "完成时间", width: 190, render: (_, o) => dateTime(o.finished_at) },
          { title: "结果", width: 100, render: (_, o) => <OperationTag op={o} /> },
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
            重试
          </Button>
        )
      }
    >
      <Descriptions
        size="small"
        column={1}
        style={{ marginBottom: 20 }}
        items={[
          { key: "by", label: "操作人", children: op.requested_by ?? "—" },
          { key: "at", label: "开始时间", children: dateTime(op.created_at) },
          ...(op.reason ? [{ key: "why", label: "原因", children: op.reason }] : []),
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
      message.success("正在重试");
      await qc.invalidateQueries({ queryKey: ["tenant", op.tenant_id] });
    } catch (e) {
      message.error(errorText(e));
    }
  };
}
