"use client";

import { usePathParams } from "@atlas/site";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { FilePreviewPage } from "@/features/files/FilePreviewPage";

function Preview() {
  const { threadId } = usePathParams("/files/[threadId]");
  const path = useSearchParams().get("path") ?? "";
  return <FilePreviewPage threadId={threadId} path={path} />;
}

export default function FilePreviewRoute() {
  return (
    <Suspense>
      <Preview />
    </Suspense>
  );
}
