import { t } from "@/i18n";
import type { AgentStatus } from "@/api/types";

export const AGENT_STATUS_META: Record<AgentStatus, { color: string; label: string }> = {
  enabled: { color: "success", label: t("common.enabled") },
  draft: { color: "default", label: t("common.draft") },
  archived: { color: "warning", label: t("agent.archived") },
};
