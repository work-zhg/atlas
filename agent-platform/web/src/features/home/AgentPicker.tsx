"use client";

/**
 * 首页输入框里选智能体：「最近用过」在前（默认的排第一），再是其他的，最后是「浏览全部智能体」。
 * ★ 以 Agent 为权限的（数字员工，多半是 TeamFlow 等业务应用在用）自己没用过的不列：要找它们去「全部智能体」
 *   （产品走查 2026-12-17 #7）。
 */
import { Dropdown } from "antd";
import { useRouter } from "next/navigation";

import type { Agent } from "@/api/types";
import { Icon } from "@/components/Icon";
import { avatarBackground, avatarLetter } from "@/features/agents/avatar";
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
  // 最近用过的（默认的排第一，其余按我最近一次用的时间）；没用过的里不列数字员工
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
    .sort((a, b) => a.name.localeCompare(b.name, "zh-CN"))
    .slice(0, 8);
  const item = (a: Agent) => ({
    key: a.id,
    label: (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
        <Avatar agent={a} size={20} />
        {a.name}
        {a.id === defaultId && (
          <span style={{ fontSize: 11, color: "var(--primary-text)", background: "var(--primary-soft)", borderRadius: 4, padding: "0 5px" }}>
            默认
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
          ...(recent.length ? [{ key: "_recent", type: "group" as const, label: "最近用过", children: recent.map(item) }] : []),
          ...(others.length ? [{ key: "_others", type: "group" as const, label: "其他智能体", children: others.map(item) }] : []),
          { type: "divider" },
          { key: "_all", icon: <Icon name="grid" size={14} />, label: "浏览全部智能体" },
        ],
        onClick: ({ key }) => (key === "_all" ? router.push("/agents") : onChange(key)),
      }}
    >
      <button type="button" className={chat.pill} aria-label="选择智能体">
        {value ? <Avatar agent={value} /> : <Icon name="bot" size={14} />}
        {value?.name ?? "选择智能体"}
        <Icon name="down" size={13} />
      </button>
    </Dropdown>
  );
}
