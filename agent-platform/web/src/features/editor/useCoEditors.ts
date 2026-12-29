"use client";

import { useEffect, useState } from "react";

import { t } from "@/i18n";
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
  const names = editors.slice(0, 2).map((e) => e.name).join(t("common.listSeparator"));
  return editors.length > 2 ? t("editors.others", { names, count: editors.length }) : t("editors.some", { names });
}
