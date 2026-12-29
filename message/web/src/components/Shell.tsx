"use client";

import type { MeOut } from "@atlas/api-types/message";
import { ConsoleFrame, type ConsoleMenu } from "@atlas/shell-ui";
import type { ReactNode } from "react";

import { t } from "@/i18n";

const MINE: ConsoleMenu = { label: t("my.title"), icon: "user", pages: [{ href: "/", label: t("my.title"), icon: "user" }] };

const MANAGED: ConsoleMenu = {
  label: t("shell.manage"),
  icon: "chat",
  pages: [
    { href: "/bots", label: t("common.bots"), icon: "bot" },
    { href: "/records", label: t("bot.records"), icon: "chat" },
    { href: "/matches", label: t("bot.matches"), icon: "users" },
  ],
};

export function Shell({ me, children }: { me: MeOut; children: ReactNode }) {
  return (
    <ConsoleFrame app="message" title={t("common.messaging")} icon="chat" home={{ href: "/" }} menus={me.manager ? [MINE, MANAGED] : [MINE]} user={{ name: me.name }}>
      {children}
    </ConsoleFrame>
  );
}
