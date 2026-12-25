"use client";

import { Suspense } from "react";

import { WorkspacePage } from "@/features/workspace/WorkspacePage";

export default function Page() {
  return (
    <Suspense>
      <WorkspacePage />
    </Suspense>
  );
}
