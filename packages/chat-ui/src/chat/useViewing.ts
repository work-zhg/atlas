"use client";

import { useEffect } from "react";

import { useAtlasHttp } from "../client";

const EVERY_MS = 30_000;

export function useViewing(threadId: string | null, running: boolean, visible: boolean): void {
  const http = useAtlasHttp();
  useEffect(() => {
    if (!threadId || !visible) return;
    const mark = () => void http.put(`/v1/threads/${threadId}/viewed`).catch(() => undefined);
    mark();
    if (!running) return;
    const timer = setInterval(mark, EVERY_MS);
    return () => clearInterval(timer);
  }, [http, threadId, running, visible]);
}
