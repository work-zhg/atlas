import { useQueries, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import type { ReferenceSource } from "./source";

const WATCH_MS = 5000;

export const sourceKey = (source: ReferenceSource, ...rest: unknown[]) => ["source", source.system, ...rest];

export function useChanges(sources: readonly ReferenceSource[], thread: string, running: boolean) {
  const qc = useQueryClient();
  const wasRunning = useRef(running);
  useEffect(() => {
    if (wasRunning.current && !running) void qc.invalidateQueries({ queryKey: ["source"] });
    wasRunning.current = running;
  }, [qc, running]);
  return useQueries({
    queries: sources.map((source) => ({
      queryKey: sourceKey(source, "changes", thread),
      queryFn: ({ signal }: { signal: AbortSignal }) => source.changes(thread, signal),
      refetchInterval: running ? WATCH_MS : (false as const),
      refetchOnWindowFocus: "always" as const,
      retry: false,
    })),
  });
}
