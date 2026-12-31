"use client";

import type { MeOut } from "@atlas/api-types/monitoring";
import { ConsoleFrame, type ConsolePage } from "@atlas/shell-ui";
import type { ReactNode } from "react";

import { t } from "@/i18n";

const PAGES: ConsolePage[] = [
  { href: "/alerts", label: t("alert.list"), icon: "bell" },
  { href: "/rules", label: t("rule.list"), icon: "gauge" },
  { href: "/views", label: t("view.list"), icon: "database" },
  { href: "/channels", label: t("channel.list"), icon: "send" },
];

export function Shell({ me, children }: { me: MeOut; children: ReactNode }) {
  return (
    <ConsoleFrame app="monitoring" title={t("common.monitoring")} icon="bell" home={{ href: "/" }} menus={[{ label: t("common.monitoring"), icon: "bell", pages: PAGES }]} user={{ name: me.name }}>
      {children}
    </ConsoleFrame>
  );
}
