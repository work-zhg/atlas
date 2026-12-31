"use client";

import { ErrorBox } from "@atlas/ui";
import { Skeleton } from "antd";

import { useScheduledTask } from "@/api/scheduled-tasks";
import { PageFrame } from "@/components/PageFrame";

import { fromTask } from "./form";
import { TaskEditor } from "./TaskEditor";

export function EditTaskPage({ id }: { id: string }) {
  const taskQ = useScheduledTask(id);
  if (taskQ.data) return <TaskEditor key={id} start={fromTask(taskQ.data)} task={taskQ.data} />;
  return (
    <PageFrame>
      {taskQ.isPending ? <Skeleton active paragraph={{ rows: 10 }} /> : <ErrorBox error={taskQ.error} onRetry={() => void taskQ.refetch()} />}
    </PageFrame>
  );
}
