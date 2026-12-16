"use client";

import { useEffect, useState } from "react";

import { type AgentEditor, agentEditingApi } from "@/api/agents";

const HEARTBEAT_MS = 20_000;

/**
 * 还有谁开着这个智能体的编辑器。编辑版本只能在保存时发现冲突（409），两个人同时改先互相知道，
 * 少白改（多人验证 2026-12-14 #8）。开着时每 20 秒心跳一次，关掉时离开；enabled = 能编辑。
 */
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

/** 「张三、李四 也在编辑」；人多时「张三、李四 等 3 人也在编辑」 */
export function coEditorsText(editors: AgentEditor[]): string {
  const names = editors.slice(0, 2).map((e) => e.name).join("、");
  return editors.length > 2 ? `${names} 等 ${editors.length} 人也在编辑` : `${names} 也在编辑`;
}
