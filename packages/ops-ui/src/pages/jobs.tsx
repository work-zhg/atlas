"use client";

/**
 * 系统任务：一个系统后台定期执行的任务（巡检、兜底、清理……）在每个实例上的运行情况。
 * 面板是共享组件 @atlas/jobs-ui，接口经运营服务转到这个系统的 /ops/v1/jobs。只能查看。
 */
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
