"use client";

import type { MeOut } from "@atlas/api-types/message";
import { ConsoleFrame, type ConsoleMenu } from "@atlas/shell-ui";
import type { ReactNode } from "react";

const MINE: ConsoleMenu = { label: "我的渠道账号", icon: "user", pages: [{ href: "/", label: "我的渠道账号", icon: "user" }] };

const MANAGED: ConsoleMenu = {
  label: "消息管理",
  icon: "chat",
  pages: [
    { href: "/bots", label: "机器人", icon: "bot" },
    { href: "/records", label: "消息记录", icon: "chat" },
    { href: "/matches", label: "账号匹配", icon: "users" },
  ],
};

export function Shell({ me, children }: { me: MeOut; children: ReactNode }) {
  return (
    <ConsoleFrame app="message" title="消息服务" icon="chat" home={{ href: "/" }} menus={me.manager ? [MINE, MANAGED] : [MINE]} user={{ name: me.name }}>
      {children}
    </ConsoleFrame>
  );
}
