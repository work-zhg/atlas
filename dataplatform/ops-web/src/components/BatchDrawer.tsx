"use client";

import { DataTable, ErrorBox, errorText, NameCell, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Checkbox, Descriptions, Drawer, Skeleton, Tag } from "antd";

import { dateTime } from "@atlas/ops-ui";
import { t } from "@/i18n";
import { pipeline, useCan } from "@/lib/api";
import { BATCH_KIND, LAYER, useBatch, useRun, type Run } from "@/lib/pipeline";

import { BatchTag, RunTag, count, elapsed, failureText } from "./tags";

const FINISHED = ["succeeded", "failed", "cancelled"];

const OUTCOME = { succeeded: t("common.succeeded"), failed: t("common.failed"), superseded: t("run.takenOver") };

export function BatchDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useBatch(id);
  const can = useCan();
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const batch = q.data?.batch_uuid === id ? q.data : undefined;
  const live = batch?.kind === "live";
  const titles = new Map(batch?.runs.map((r) => [r.run_uuid, r]));

  const rerun = (run: Run) => {
    let downstream = true;
    modal.confirm({
      title: t("run.confirmRerun", { title: run.title }),
      content: (
        <>
          <p style={{ marginTop: 0 }}>{t("run.rerunEffect", { date: run.biz_date })}</p>
          <Checkbox defaultChecked onChange={(e) => (downstream = e.target.checked)}>
            {t("backfill.downstream")}
          </Checkbox>
        </>
      ),
      okText: t("run.run"),
      onOk: async () => {
        try {
          await pipeline.post(`/pipeline/runs/${run.run_uuid}/rerun`, { with_downstream: downstream });
          message.success(t("run.submitted"));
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
            {batch.biz_date} {BATCH_KIND[batch.kind]}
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
              { key: "at", label: t("run.startedAt"), children: dateTime(batch.opened_at) },
              { key: "cost", label: t("common.duration"), children: elapsed(batch.opened_at, batch.finished_at) },
              { key: "done", label: t("run.progress"), children: `${batch.succeeded} / ${batch.total}` },
            ]}
          />
          <DataTable
            inset
            rowKey="run_uuid"
            dataSource={batch.runs}
            expandable={{ expandedRowRender: (r) => <Attempts id={r.run_uuid} live={live} /> }}
            columns={[
              {
                title: t("run.task"),
                minWidth: 200,
                render: (_, r) => <NameCell name={r.title} sub={r.task} mono />,
              },
              { title: t("table.layer"), width: 70, render: (_, r) => (r.layer ? LAYER[r.layer] : "—") },
              { title: t("common.status"), width: 130, render: (_, r) => <RunTag run={r} /> },
              { title: t("common.duration"), width: 110, render: (_, r) => <span className="ops-nw">{elapsed(r.started_at, r.finished_at)}</span> },
              {
                title: t("run.detail"),
                minWidth: 180,
                render: (_, r) => {
                  const failure = failureText(r);
                  if (failure) return <span className="ops-bad">{failure}</span>;
                  const blocked = r.waits_for.map((u) => titles.get(u)).filter((u) => u && u.status !== "succeeded");
                  return r.status === "waiting" && blocked.length > 0 ? (
                    <span className="ops-muted">{t("run.waitingFor", { names: blocked.map((u) => u!.title).join(t("common.listSeparator")) })}</span>
                  ) : null;
                },
              },
              {
                title: t("common.actions"),
                width: 100,
                render: (_, r) =>
                  FINISHED.includes(r.status) &&
                  !live &&
                  r.task !== null && (
                    <RowActions items={[{ key: "rerun", label: t("run.rerun"), primary: true, disabled: !can.write, hint: can.hint, onClick: () => rerun(r) }]} />
                  ),
              },
            ]}
          />
        </>
      )}
    </Drawer>
  );
}

function Attempts({ id, live }: { id: string; live: boolean }) {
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
        empty={t("run.notRun")}
        dataSource={run.attempts}
        columns={[
          { title: t("run.attemptNo"), width: 90, render: (_, a) => t("run.attempt", { number: a.attempt_no }) },
          { title: t("run.startedAt"), render: (_, a) => <span className="ops-nw">{dateTime(a.started_at)}</span> },
          { title: t("common.duration"), render: (_, a) => <span className="ops-nw">{elapsed(a.started_at, a.finished_at)}</span> },
          { title: t("run.rowsRead"), align: "right", render: (_, a) => count(a.rows_read) },
          { title: t("run.rowsWritten"), align: "right", render: (_, a) => count(a.rows_written) },
          {
            title: t("common.result"),
            render: (_, a) => (
              <>
                {a.outcome ? OUTCOME[a.outcome] : t("common.running")}
                {live && a.outcome === "succeeded" && !!a.rows_read && a.rows_written === 0 && <div className="ops-sub">{t("run.unchanged")}</div>}
                {a.borrowed_from && <div className="ops-sub">{t("run.borrowed", { date: a.borrowed_from })}</div>}
                {a.error && a.error !== run.error && <div className="ops-sub">{a.error}</div>}
              </>
            ),
          },
        ]}
      />
      {checks.length > 0 && (
        <>
          <div className="ops-subhead">{t("check.title")}</div>
          {checks.map((c, i) => (
            <div key={`${c.code}-${i}`} className="ops-row" style={{ gap: 8, marginBottom: 4 }}>
              <Tag color={c.passed ? "success" : c.level === "block" ? "error" : "warning"}>{c.passed ? t("check.passed") : c.level === "block" ? t("check.failed") : t("check.warning")}</Tag>
              <span>{c.message}</span>
            </div>
          ))}
        </>
      )}
    </>
  );
}
