import type { AgentStatus } from "@/api/types";

export const AGENT_STATUS_META: Record<AgentStatus, { color: string; label: string }> = {
  enabled: { color: "success", label: "已启用" },
  draft: { color: "default", label: "草稿" },
  archived: { color: "warning", label: "已归档" },
};
