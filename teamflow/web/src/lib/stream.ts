"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { ApiError, send } from "@atlas/web-core";

import { client } from "./api";
import type { ProcessEvent } from "./types";

const BACKOFF = [1000, 2000, 5000, 10000];

export function useProcessStream(processId: string | undefined, after: number | undefined) {
  const qc = useQueryClient();
  const start = useRef<{ pid?: string; seq?: number }>({});
  if (start.current.pid !== processId) start.current = { pid: processId };
  if (after !== undefined && start.current.seq === undefined) start.current.seq = after;
  const ready = start.current.seq !== undefined;

  useEffect(() => {
    if (!processId || !ready) return;
    const ctl = new AbortController();
    let cursor = start.current.seq ?? 0;
    let tries = 0;

    const onEvent = (ev: ProcessEvent) => {
      cursor = Math.max(cursor, ev.seq);
      qc.setQueryData<ProcessEvent[]>(["process", processId, "events"], (old) =>
        old && !old.some((e) => e.seq === ev.seq) ? [...old, ev] : old,
      );
      void qc.invalidateQueries({ queryKey: ["process", processId], exact: true });
      void qc.invalidateQueries({ queryKey: ["process", processId, "form"] });
      if (ev.node_id) void qc.invalidateQueries({ queryKey: ["node", processId, ev.node_id] });
      if (ev.type.startsWith("submission") || ev.type === "space.uploaded")
        void qc.invalidateQueries({ queryKey: ["process", processId, "space"] });
      if (ev.type.startsWith("review") || ev.type.startsWith("vote")) void qc.invalidateQueries({ queryKey: ["todos"] });
    };

    const connect = async (): Promise<void> => {
      while (!ctl.signal.aborted) {
        try {
          const res = await send(client, `/processes/${processId}/stream`, {
            query: { after: cursor },
            headers: { Accept: "text/event-stream" },
            signal: ctl.signal,
          });
          if (!res.body) throw new Error(String(res.status));
          tries = 0;
          const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
          let buf = "";
          for (;;) {
            const { value, done } = await reader.read();
            if (done) break;
            buf += value;
            let i: number;
            while ((i = buf.indexOf("\n\n")) >= 0) {
              const frame = buf.slice(0, i);
              buf = buf.slice(i + 2);
              const data = frame
                .split("\n")
                .filter((l) => l.startsWith("data:"))
                .map((l) => l.slice(5).trimStart())
                .join("\n");
              if (data) onEvent(JSON.parse(data) as ProcessEvent);
            }
          }
        } catch (e) {
          if (ctl.signal.aborted) return;
          if (e instanceof ApiError && e.status < 500) return;
        }
        await new Promise((r) => setTimeout(r, BACKOFF[Math.min(tries++, BACKOFF.length - 1)]));
      }
    };
    void connect();
    return () => ctl.abort();
  }, [processId, ready, qc]);
}
