import { createContext, useContext } from "react";

import type { RunState, SubagentRun, ToolCall } from "@atlas/chat-ui/src/lib/run-reducer";

export function findSubagent(root: RunState, runId: string): SubagentRun | undefined {
  return (
    root.subagents.find((x) => x.runId === runId) ??
    Object.values(root.subRuns)
      .flatMap((r) => r.subagents)
      .find((x) => x.runId === runId)
  );
}

export interface ChatCtxValue {
  threadId: string;
  resolveFile: (toolPath: string) => string | null;
  openFile: (path: string) => void;
  openStep: (call: ToolCall) => void;
  openSubRun: (run: SubagentRun, subId: string | undefined, root: RunState) => void;
}

export const ChatCtx = createContext<ChatCtxValue | null>(null);

export function useChat(): ChatCtxValue {
  const c = useContext(ChatCtx);
  if (!c) throw new Error("缺少 ChatCtx");
  return c;
}
