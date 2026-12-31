"use client";

import { usePathParams } from "@atlas/site";

import { EditTaskPage } from "@/features/tasks/EditTaskPage";

export default function Page() {
  return <EditTaskPage id={usePathParams("/tasks/[taskId]/edit").taskId} />;
}
