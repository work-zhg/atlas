"use client";

import { JobsPanel } from "@atlas/jobs-ui";
import { PageHead } from "@atlas/ui";

import { opsEndpoint } from "../api";

export function JobsPage({ system }: { system: string }) {
  return (
    <>
      <PageHead title="系统任务" sub="后台定期执行的任务（兜底、巡检、清理……）。每个实例各跑一份，只能查看" />
      <JobsPanel endpoint={`${opsEndpoint(system)}/jobs`} />
    </>
  );
}
