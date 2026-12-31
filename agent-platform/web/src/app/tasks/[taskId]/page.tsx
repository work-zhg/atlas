"use client";

import { usePathParams } from "@atlas/site";
import { Suspense } from "react";

import { TaskDetailPage } from "@/features/tasks/TaskDetailPage";

export default function Page() {
  const { taskId } = usePathParams("/tasks/[taskId]");
  return (
    <Suspense>
      <TaskDetailPage id={taskId} />
    </Suspense>
  );
}
