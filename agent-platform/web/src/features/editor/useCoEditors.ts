"use client";

import { useEffect, useState } from "react";

import { type AgentEditor, agentEditingApi } from "@/api/agents";

const HEARTBEAT_MS = 20_000;

export function useCoEditors(agentId: string, enabled: boolean): AgentEditor[] {
  const [editors, setEditors] = useState<AgentEditor[]>([]);
  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    const beat = () =>
      agentEditingApi
        .heartbeat(agentId)
        .then((r) => {
          if (!stopped) setEditors(r.editors);
        })
        .catch(() => undefined);
    void beat();
    const timer = window.setInterval(beat, HEARTBEAT_MS);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      setEditors([]);
      void agentEditingApi.leave(agentId).catch(() => undefined);
    };
  }, [agentId, enabled]);
  return editors;
}

export function coEditorsText(editors: AgentEditor[]): string {
  const names = editors.slice(0, 2).map((e) => e.name).join("、");
  return editors.length > 2 ? `${names} 等 ${editors.length} 人也在编辑` : `${names} 也在编辑`;
}
