import { t } from "../i18n";
import { isTerminalEvent, parseTraceEvent, type AnyTraceEvent } from "./events";
import { ApiError, apiUrl, type ClientConfig } from "@atlas/web-core";

const SSE_MIME = "text/event-stream";

const BACKOFF_MS = [500, 1000, 2000, 4000, 8000];

export interface ThreadStreamOptions {
  client: ClientConfig;
  threadId: string;
  lastSeq?: number;
  signal: AbortSignal;
  onEvent: (event: AnyTraceEvent) => void;
  onOpen?: () => void;
  onDisconnect?: () => void;
  cursor?: () => number;
  onTurnEnd?: (runId: string) => void;
  onError?: (error: Error) => void;
  maxRetries?: number;
}

class FatalError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function readFrames(
  body: ReadableStream<Uint8Array>,
  onFrame: (frame: string) => void,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buf = "";

  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf = (buf + decoder.decode(value, { stream: true })).replace(/\r\n/g, "\n");

      let idx: number;
      while ((idx = buf.indexOf("\n\n")) !== -1) {
        onFrame(buf.slice(0, idx));
        buf = buf.slice(idx + 2);
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}

function frameData(frame: string): string | null {
  const parts: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith("data:")) parts.push(line.slice(5).replace(/^ /, ""));
  }
  return parts.length > 0 ? parts.join("\n") : null;
}

export async function streamThreadEvents(opts: ThreadStreamOptions): Promise<void> {
  const {
    client,
    threadId,
    signal,
    onEvent,
    onOpen,
    onDisconnect,
    onTurnEnd,
    onError,
    cursor,
    maxRetries = 6,
  } = opts;

  let lastSeq = opts.lastSeq ?? 0;
  let attempt = 0;
  let refreshed = false;

  while (!signal.aborted) {
    try {
      const headers: Record<string, string> = { Accept: SSE_MIME, ...(client.headers?.() ?? {}) };
      const from = cursor ? cursor() : lastSeq;
      if (from > 0) headers["Last-Event-ID"] = String(from);

      const res = await fetch(apiUrl(`/v1/threads/${threadId}/events`, undefined, client.apiBase), {
        headers,
        signal,
        credentials: "same-origin",
      });

      if (res.status === 401 && client.refresh && !refreshed) {
        refreshed = true;
        if (await client.refresh()) continue;
      }
      if (res.status >= 400 && res.status < 500) {
        throw new FatalError(res.status, t("run.streamRejected", { status: res.status }));
      }
      if (!res.ok || !res.body) {
        throw new Error(String(res.status));
      }

      attempt = 0;
      refreshed = false;
      onOpen?.();

      await readFrames(res.body, (frame) => {
        const raw = frameData(frame);
        if (!raw) return;
        const event = parseTraceEvent(raw);
        if (!event) return;

        if (event.thread_seq > lastSeq) lastSeq = event.thread_seq;
        onEvent(event);
        if (event.depth === 0 && isTerminalEvent(event.type)) onTurnEnd?.(event.run_id);
      });
    } catch (err) {
      if (signal.aborted) return;
      if (err instanceof FatalError) {
        onError?.(new ApiError(err.status, "SSE_REJECTED", err.message));
        return;
      }
    }

    if (signal.aborted) break;
    onDisconnect?.();

    if (++attempt > maxRetries) {
      onError?.(new Error(t("run.streamLost", { tries: maxRetries })));
      return;
    }
    const delay = BACKOFF_MS[Math.min(attempt - 1, BACKOFF_MS.length - 1)]!;
    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, delay);
      signal.addEventListener("abort", () => {
        clearTimeout(timer);
        resolve();
      }, { once: true });
    });
  }
}
