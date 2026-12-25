"use client";

/**
 * 定时任务（运营管理员）：TeamFlow 的实例任务（投递器兜底扫描、通知）在每个实例上的运行情况。
 * 面板是共享组件 @atlas/jobs-ui；接口只给能维护流程市场的人（api/app.py）。
 */
import { PageHead } from "@atlas/ui";
import { JobsPanel } from "@atlas/jobs-ui";

import { Page } from "@/components/ui";
import { API_ROOT } from "@/lib/api";

const ENDPOINT = `${API_ROOT}/jobs`;

export default function JobsPage() {
  return (
    <Page>
      <PageHead title="定时任务" sub="后台定期执行的任务（系统机制，每个实例各跑一份，只能查看）" />
      <JobsPanel endpoint={ENDPOINT} />
    </Page>
  );
}
