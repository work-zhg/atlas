"use client";

import { ConsoleFrame, type ConsoleMenu } from "@atlas/shell-ui";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import type { Me } from "@/lib/types";

const READING = "/projects/";

export function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const reading = usePathname().startsWith(READING);
  const menus: ConsoleMenu[] = [{ label: t("common.projects"), icon: "book", pages: [{ href: "/", label: t("common.projects"), icon: "book", current: true }] }];
  return (
    <ConsoleFrame app="wiki" title="Wiki" icon="book" home={{ href: "/" }} menus={menus} user={{ name: me.name }} bare={reading}>
      {children}
    </ConsoleFrame>
  );
}
