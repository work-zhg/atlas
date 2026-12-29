"use client";

import { Dropdown } from "antd";
import { useRouter } from "next/navigation";

import { t } from "@/i18n";
import type { Agent } from "@/api/types";
import { avatarBackground, avatarLetter } from "@/features/agents/avatar";
import { Icon } from "@atlas/ui";
import { byName } from "@atlas/web-core";
import chat from "@atlas/chat-ui/src/chat/chat.module.css";

function Avatar({ agent, size = 18 }: { agent: Pick<Agent, "id" | "name" | "avatar_key">; size?: number }) {
  return (
    <span
      aria-hidden="true"
      style={{
        width: size,
        height: size,
        borderRadius: 5,
        background: avatarBackground(agent.avatar_key, agent.id),
        color: "#fff",
        fontSize: Math.round(size * 0.5),
        fontWeight: 700,
        display: "inline-grid",
        placeItems: "center",
        flex: "none",
      }}
    >
      {avatarLetter(agent.name)}
    </span>
  );
}

export function AgentPicker({
  agents,
  value,
  defaultId,
  onChange,
}: {
  agents: Agent[];
  value?: Agent;
  defaultId?: string;
  onChange: (id: string) => void;
}) {
  const router = useRouter();
  const recent = agents
    .filter((a) => a.id === defaultId || a.last_used_at)
    .sort(
      (a, b) =>
        Number(b.id === defaultId) - Number(a.id === defaultId) ||
        (b.last_used_at ?? "").localeCompare(a.last_used_at ?? ""),
    )
    .slice(0, 5);
  const others = agents
    .filter((a) => !recent.includes(a) && a.auth_subject !== "agent")
    .sort((a, b) => byName(a.name, b.name))
    .slice(0, 8);
  const item = (a: Agent) => ({
    key: a.id,
    label: (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
        <Avatar agent={a} size={20} />
        {a.name}
        {a.id === defaultId && (
          <span style={{ fontSize: 11, color: "var(--primary-text)", background: "var(--primary-soft)", borderRadius: 4, padding: "0 5px" }}>
            {t("agent.default")}
          </span>
        )}
      </span>
    ),
  });
  return (
    <Dropdown
      trigger={["click"]}
      menu={{
        selectable: true,
        selectedKeys: value ? [value.id] : [],
        style: { maxHeight: 460, overflowY: "auto" },
        items: [
          ...(recent.length ? [{ key: "_recent", type: "group" as const, label: t("picker.recent"), children: recent.map(item) }] : []),
          ...(others.length ? [{ key: "_others", type: "group" as const, label: t("picker.others"), children: others.map(item) }] : []),
          { type: "divider" },
          { key: "_all", icon: <Icon name="grid" size={14} />, label: t("picker.browseAll") },
        ],
        onClick: ({ key }) => (key === "_all" ? router.push("/agents") : onChange(key)),
      }}
    >
      <button type="button" className={chat.pill} aria-label={t("picker.choose")}>
        {value ? <Avatar agent={value} /> : <Icon name="bot" size={14} />}
        {value?.name ?? t("picker.choose")}
        <Icon name="down" size={13} />
      </button>
    </Dropdown>
  );
}
