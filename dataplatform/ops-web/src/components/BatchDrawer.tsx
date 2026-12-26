"use client";

import { DataTable, ErrorBox, errorText, NameCell, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Checkbox, Descriptions, Drawer, Skeleton, Tag } from "antd";

import { dateTime } from "@atlas/ops-ui";
import { pipeline, useCan } from "@/lib/api";
import { LAYER, useBatch, useRun, type Run } from "@/lib/pipeline";

import { BatchTag, FAILURE, RunTag, count, elapsed } from "./tags";

const FINISHED = ["succeeded", "failed", "cancelled"];

const OUTCOME = { succeeded: "成功", failed: "失败", superseded: "已由其他实例接管" };

export function BatchDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useBatch(id);
  const can = useCan();
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const batch = q.data?.batch_uuid === id ? q.data : undefined;
  const titles = new Map(batch?.runs.map((r) => [r.run_uuid, r]));

  const rerun = (run: Run) => {
    let downstream = true;
    modal.confirm({
      title: `重新执行「${run.title}」？`,
      content: (
        <>
          <p style={{ marginTop: 0 }}>业务日期 {run.biz_date}，执行成功并通过校验后更新报表数据。</p>
          <Checkbox defaultChecked onChange={(e) => (downstream = e.target.checked)}>
            同时重新计算下游表
          </Checkbox>
        </>
      ),
      okText: "执行",
      onOk: async () => {
        try {
          await pipeline.post(`/pipeline/runs/${run.run_uuid}/rerun`, { with_downstream: downstream });
          message.success("已提交执行");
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
            {batch.biz_date} {batch.kind === "daily" ? "每日同步" : "补数"}
            <BatchTag status={batch.status} />
          </div>
        )
      }
    >
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      {!batch ? (
        !q.error && <Skeleton active />
      ) : (
        <>
          <Descriptions
            column={3}
            style={{ marginBottom: 12 }}
            items={[
              { key: "at", label: "开始时间", children: dateTime(batch.opened_at) },
              { key: "cost", label: "耗时", children: elapsed(batch.opened_at, batch.finished_at) },
              { key: "done", label: "进度", children: `${batch.succeeded} / ${batch.total}` },
            ]}
          />
          <DataTable
            inset
            rowKey="run_uuid"
            dataSource={batch.runs}
            expandable={{ expandedRowRender: (r) => <Attempts id={r.run_uuid} /> }}
            columns={[
              {
                title: "任务",
                minWidth: 200,
                render: (_, r) => <NameCell name={r.title} sub={r.task} mono />,
              },
              { title: "分层", width: 70, render: (_, r) => (r.layer ? LAYER[r.layer] : "—") },
              { title: "状态", width: 130, render: (_, r) => <RunTag run={r} /> },
              { title: "耗时", width: 110, render: (_, r) => <span className="ops-nw">{elapsed(r.started_at, r.finished_at)}</span> },
              {
                title: "详情",
                minWidth: 180,
                render: (_, r) => {
                  if (r.failure_kind && r.status !== "succeeded")
                    return <span className="ops-bad">{FAILURE[r.failure_kind]}</span>;
                  const blocked = r.waits_for.map((u) => titles.get(u)).filter((u) => u && u.status !== "succeeded");
                  return r.status === "waiting" && blocked.length > 0 ? (
                    <span className="ops-muted">等待 {blocked.map((u) => u!.title).join("、")}</span>
                  ) : null;
                },
              },
              {
                title: "操作",
                width: 100,
                render: (_, r) =>
                  FINISHED.includes(r.status) &&
                  r.task !== null && (
                    <RowActions items={[{ key: "rerun", label: "重新执行", primary: true, disabled: !can.write, hint: can.hint, onClick: () => rerun(r) }]} />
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
  const { data: run, error, refetch } = useRun(id);
  if (error) return <ErrorBox error={error} onRetry={() => void refetch()} />;
  if (run?.run_uuid !== id) return <Skeleton active />;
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
        empty="尚未执行"
        dataSource={run.attempts}
        columns={[
          { title: "执行次数", width: 90, render: (_, a) => `第 ${a.attempt_no} 次` },
          { title: "开始时间", render: (_, a) => <span className="ops-nw">{dateTime(a.started_at)}</span> },
          { title: "耗时", render: (_, a) => <span className="ops-nw">{elapsed(a.started_at, a.finished_at)}</span> },
          { title: "读取行数", align: "right", render: (_, a) => count(a.rows_read) },
          { title: "写入行数", align: "right", render: (_, a) => count(a.rows_written) },
          {
            title: "结果",
            render: (_, a) => (
              <>
                {a.outcome ? OUTCOME[a.outcome] : "运行中"}
                {a.borrowed_from && <div className="ops-sub">当日数据已不可用，使用 {a.borrowed_from} 的数据</div>}
                {a.error && a.error !== run.error && <div className="ops-sub">{a.error}</div>}
              </>
            ),
          },
        ]}
      />
      {checks.length > 0 && (
        <>
          <div className="ops-subhead">数据校验</div>
          {checks.map((c, i) => (
            <div key={`${c.code}-${i}`} className="ops-row" style={{ gap: 8, marginBottom: 4 }}>
              <Tag color={c.passed ? "success" : c.level === "block" ? "error" : "warning"}>{c.passed ? "通过" : c.level === "block" ? "未通过" : "警告"}</Tag>
              <span>{c.message}</span>
            </div>
          ))}
        </>
      )}
    </>
  );
}
