"use client";

/**
 * 一个批次：这一天的每个任务跑到哪了。展开一行看每次尝试（读了多少、写了多少、为什么失败）和检查结果；
 * 失败的、要重算的可以重跑，默认连同它的下游。
 */
import { DataTable, errorText, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Checkbox, Drawer, Spin, Tag } from "antd";

import { ErrorBox } from "@/components/common";
import { dateTime } from "@/lib/format";
import { LAYER, useBatch, usePipeline, useRun, type Run } from "@/lib/pipeline";

import { BatchTag, FAILURE, RunTag, count, elapsed } from "./tags";

const FINISHED = ["succeeded", "failed", "cancelled"];

export function BatchDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useBatch(id);
  const { api, writable } = usePipeline();
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const batch = q.data?.batch_uuid === id ? q.data : undefined;
  const titles = new Map(batch?.runs.map((r) => [r.run_uuid, r]));

  const rerun = (run: Run) => {
    let downstream = true;
    modal.confirm({
      title: `重跑「${run.title}」${run.biz_date}？`,
      content: (
        <>
          <p style={{ marginTop: 0 }}>算完、检查通过才换上去；在那之前，看报表的人看到的还是现在这一版。</p>
          <Checkbox defaultChecked onChange={(e) => (downstream = e.target.checked)}>
            用到它的表也一起重算
          </Checkbox>
        </>
      ),
      okText: "重跑",
      onOk: async () => {
        try {
          await api!.post(`/pipeline/runs/${run.run_uuid}/rerun`, { with_downstream: downstream });
          message.success("已经排上队");
          await qc.invalidateQueries({ queryKey: ["pipeline"] });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  };

  return (
    <Drawer
      open
      width={960}
      onClose={onClose}
      title={
        batch && (
          <div className="ops-row">
            {batch.biz_date} {batch.kind === "daily" ? "每日批次" : "补数据"}
            <BatchTag status={batch.status} />
          </div>
        )
      }
    >
      <ErrorBox error={q.error} />
      {!batch ? (
        <Spin />
      ) : (
        <>
          <div className="ops-sub" style={{ marginBottom: 12 }}>
            {dateTime(batch.opened_at)} 开始 · 用时 {elapsed(batch.opened_at, batch.finished_at)} · {batch.succeeded} / {batch.total} 成功
            {batch.failed > 0 && ` · ${batch.failed} 个失败`}
          </div>
          <DataTable
            inset
            rowKey="run_uuid"
            dataSource={batch.runs}
            expandable={{ expandedRowRender: (r) => <Attempts id={r.run_uuid} /> }}
            columns={[
              {
                title: "任务",
                render: (_, r) => (
                  <>
                    <div>{r.title}</div>
                    <div className="ops-sub ops-mono">{r.task ?? "—"}</div>
                  </>
                ),
              },
              { title: "分层", width: 70, render: (_, r) => (r.layer ? LAYER[r.layer] : "—") },
              { title: "状态", width: 130, render: (_, r) => <RunTag run={r} /> },
              { title: "用时", width: 110, render: (_, r) => <span className="ops-nw">{elapsed(r.started_at, r.finished_at)}</span> },
              {
                title: "说明",
                render: (_, r) => {
                  if (r.failure_kind && r.status !== "succeeded")
                    return <span style={{ color: "var(--danger)" }}>{FAILURE[r.failure_kind] ?? r.error}</span>;
                  const blocked = r.waits_for.map((u) => titles.get(u)).filter((u) => u && u.status !== "succeeded");
                  return r.status === "waiting" && blocked.length > 0 ? (
                    <span className="ops-muted">等 {blocked.map((u) => u!.title).join("、")}</span>
                  ) : null;
                },
              },
              {
                width: 80,
                render: (_, r) => (
                  <RowActions
                    items={[writable && FINISHED.includes(r.status) && r.task !== null && { key: "rerun", label: "重跑", primary: true, onClick: () => rerun(r) }]}
                  />
                ),
              },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}

function Attempts({ id }: { id: string }) {
  const { data: run, error } = useRun(id);
  if (error) return <ErrorBox error={error} />;
  if (run?.run_uuid !== id) return <Spin size="small" />;
  const checks = run.checks.filter((c) => c.attempt_no === run.attempt_no);
  return (
    <>
      {run.error && run.status !== "succeeded" && (
        <pre className="ops-json" style={{ marginTop: 0, whiteSpace: "pre-wrap" }}>
          {run.error}
        </pre>
      )}
      <DataTable
        inset
        rowKey="attempt_no"
        empty="还没开始跑"
        dataSource={run.attempts}
        columns={[
          { title: "第几次", dataIndex: "attempt_no", width: 70 },
          { title: "开始", render: (_, a) => <span className="ops-nw">{dateTime(a.started_at)}</span> },
          { title: "用时", render: (_, a) => <span className="ops-nw">{elapsed(a.started_at, a.finished_at)}</span> },
          { title: "源头行数", align: "right", render: (_, a) => count(a.rows_read) },
          { title: "写入行数", align: "right", render: (_, a) => count(a.rows_written) },
          {
            title: "结果",
            render: (_, a) => (
              <>
                {a.outcome === "succeeded" ? "成功" : a.outcome === "failed" ? "失败" : a.outcome === "superseded" ? "执行器断了，换了一个接着跑" : "进行中"}
                {a.borrowed_from && <div className="ops-sub">那天的数据业务库里已经没有，用的是 {a.borrowed_from} 的</div>}
                {a.error && a.error !== run.error && <div className="ops-sub">{a.error}</div>}
              </>
            ),
          },
        ]}
      />
      {checks.length > 0 && (
        <>
          <div className="ops-subhead">换上去之前的检查</div>
          {checks.map((c, i) => (
            // 同一项检查可以有好几条（每个要对账的列一条）
            <div key={`${c.code}-${i}`} className="ops-row" style={{ gap: 8, marginBottom: 4 }}>
              <Tag color={c.passed ? "success" : c.level === "block" ? "error" : "warning"}>{c.passed ? "通过" : c.level === "block" ? "不通过" : "提醒"}</Tag>
              <span>{c.message}</span>
            </div>
          ))}
        </>
      )}
    </>
  );
}
