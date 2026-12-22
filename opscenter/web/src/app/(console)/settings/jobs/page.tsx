"use client";

/**
 * 系统任务：各系统后台定期执行的任务（入库巡检、兜底、清理……）在每个实例上的运行情况。
 * 面板是共享组件 @atlas/jobs-ui，接口经系统代理转到各系统的 /ops/v1/jobs。只能查看。
 */
import { PageHead } from "@atlas/ui";
import { JobsPanel } from "@atlas/jobs-ui";
import { Tabs } from "antd";

import { refreshSession, sys, writeHeaders } from "@/lib/api";
import { useAccess, useSystems, withCapability } from "@/lib/session";

export default function JobsPage() {
  const { data: systems } = useSystems();
  const acc = useAccess();
  return (
    <>
      <PageHead title="系统任务" sub="各系统的后台任务（兜底、巡检、清理……）。是系统机制，每个实例各跑一份，只能查看" />
      <Tabs
        items={withCapability(systems, "jobs")
          .filter((s) => acc.read(s.module))
          .map((s) => ({
          key: s.code,
          label: s.name,
          children: <JobsPanel endpoint={`${sys(s.code).endpoint}/jobs`} headers={writeHeaders} refresh={refreshSession} />,
        }))}
      />
    </>
  );
}
