"use client";

import type { MeOut } from "@atlas/api-types/monitoring";
import { ConsoleFrame, type ConsolePage } from "@atlas/shell-ui";
import type { ReactNode } from "react";

import { t } from "@/i18n";

const SEEN: ConsolePage[] = [
  { href: "/alerts", label: t("alert.list"), icon: "bell" },
  { href: "/rules", label: t("rule.list"), icon: "gauge" },
];
const CHANNELS: ConsolePage = { href: "/channels", label: t("channel.list"), icon: "send" };

export function Shell({ me, children }: { me: MeOut; children: ReactNode }) {
  const pages = [...(me.categories.length ? SEEN : []), ...(me.channels ? [CHANNELS] : [])];
  return (
    <ConsoleFrame app="monitoring" title={t("app.title")} icon="bell" home={{ href: "/" }} menus={[{ label: t("app.title"), icon: "bell", pages }]} user={{ name: me.name }}>
      {children}
    </ConsoleFrame>
  );
}
