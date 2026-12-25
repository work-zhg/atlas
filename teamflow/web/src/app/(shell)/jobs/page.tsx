"use client";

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
