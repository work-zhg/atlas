"use client";

import { ConsoleFrame, type ConsoleMenu } from "@atlas/shell-ui";
import { errorText } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Button, Result, Spin } from "antd";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";

const DATA_PAGES = [
  { href: "/datasets", label: t("dataset.title"), icon: "table" as const },
  { href: "/views", label: t("origin.view"), icon: "database" as const },
  { href: "/connections", label: t("source.title"), icon: "server" as const },
];

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { data: me, error } = useMe();
  const status = error instanceof ApiError ? error.status : null;

  useEffect(() => {
    if (status === 401) window.location.assign(loginUrl());
  }, [status]);

  if (status === 403) {
    return (
      <Result
        status="403"
        title={t("common.noAccess")}
        subTitle={t("gate.askToGrant")}
        extra={<Button onClick={() => void logout()}>{t("common.switchAccount")}</Button>}
      />
    );
  }
  if (error && status !== 401) return <Result status="error" title={t("common.loadFailed")} subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;

  const inData = DATA_PAGES.some((p) => pathname.startsWith(p.href));
  const menus: ConsoleMenu[] = [
    { label: t("dashboard.title"), icon: "board", pages: [{ href: "/dashboards", label: t("dashboard.title"), icon: "board", current: !inData }] },
    me.manager
      ? { label: t("nav.data"), icon: "table", pages: DATA_PAGES }
      : { label: t("dataset.title"), icon: "table", pages: DATA_PAGES.slice(0, 1) },
  ];
  return (
    <ConsoleFrame
      app="report"
      title={t("common.reports")}
      icon="chart"
      home={{ href: "/" }}
      menus={menus}
      user={{ name: me.name, detail: me.platform ? t("nav.platformRole") : me.manager ? t("nav.role") : undefined }}
      bare={!inData}
    >
      {children}
    </ConsoleFrame>
  );
}
