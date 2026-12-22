"use client";

/**
 * 名称与状态（列表和详情共用）。
 *
 * 状态只有「启用 / 运行中」（原型的「已暂停」要等集群任务）；连续失败单独一行红字 —— 系统机制一直
 * 失败时列表上要看得出来，不能只显示一个绿点。
 */
import { Badge, Tooltip, Typography, theme } from "antd";

import type { InstanceJobOut, JobReplica, JobRow } from "./api";
import { duration, relative } from "./format";

export function useMono() {
  const { token } = theme.useToken();
  return { fontFamily: token.fontFamilyCode };
}

export const SYSTEM_HINT = "系统机制：系统运行必需，定义写在代码里，只能查看";

export function JobName({ job }: { job: Pick<JobRow, "type" | "description"> }) {
  return (
    <span>
      <Tooltip title={SYSTEM_HINT}>
        <span style={{ marginRight: 6 }}>🔒</span>
      </Tooltip>
      {job.description || job.type}
    </span>
  );
}

function Sub({ children, danger }: { children: React.ReactNode; danger?: boolean }) {
  return (
    <div style={{ fontSize: 12 }}>
      <Typography.Text type={danger ? "danger" : "secondary"}>{children}</Typography.Text>
    </div>
  );
}

const latest = (times: (string | null)[]) =>
  times.reduce<string | null>((a, b) => (b && (!a || Date.parse(b) > Date.parse(a)) ? b : a), null);

/** 一个任务在全部实例上的概况：有实例在跑就算运行中；有实例连续失败就写出有几个 */
export function JobSummary({ replicas, now }: { replicas: JobReplica[]; now: number }) {
  const [first, ...others] = replicas;
  if (first && others.length === 0) return <JobStatus job={first.job} now={now} />;
  const jobs = replicas.map((r) => r.job);
  const running = jobs.filter((j) => j.running).length;
  const failing = jobs.filter((j) => j.consecutive_failures > 0).length;
  const finished = latest(jobs.map((j) => j.last_finished_at));
  return (
    <div>
      {running > 0 ? (
        <Badge status="processing" text={`${running} 个实例运行中`} />
      ) : (
        <Badge status="success" text="启用" />
      )}
      <Sub>{finished ? `上一轮 ${relative(finished, now)}` : "还没跑过"}</Sub>
      {failing > 0 && <Sub danger>{failing} 个实例连续失败</Sub>}
    </div>
  );
}

export function JobStatus({ job, now }: { job: InstanceJobOut; now: number }) {
  return (
    <div>
      {job.running ? <Badge status="processing" text="运行中" /> : <Badge status="success" text="启用" />}
      {job.running && job.last_started_at ? (
        <Sub>已跑 {duration(Math.max(0, now - Date.parse(job.last_started_at)) / 1000)}</Sub>
      ) : (
        <Sub>{job.last_finished_at ? `上一轮 ${relative(job.last_finished_at, now)}` : "还没跑过"}</Sub>
      )}
      {job.consecutive_failures > 0 && <Sub danger>连续失败 {job.consecutive_failures} 次</Sub>}
    </div>
  );
}
