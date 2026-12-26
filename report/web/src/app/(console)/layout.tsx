"use client";

import { ConsoleFrame, type ConsoleMenu } from "@atlas/shell-ui";
import { errorText } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Button, Result, Spin } from "antd";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { useMe } from "@/lib/hooks";

const DATA_PAGES = [
  { href: "/datasets", label: "数据集", icon: "table" as const },
  { href: "/connections", label: "数据源", icon: "db" as const },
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
        title="无访问权限"
        subTitle="请联系管理员授权"
        extra={<Button onClick={() => void logout()}>切换账号</Button>}
      />
    );
  }
  if (error && status !== 401) return <Result status="error" title="加载失败" subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;

  const inData = DATA_PAGES.some((p) => pathname.startsWith(p.href));
  const menus: ConsoleMenu[] = [
    { label: "看板", icon: "board", pages: [{ href: "/dashboards", label: "看板", icon: "board", current: !inData }] },
    me.manager
      ? { label: "数据", icon: "table", pages: DATA_PAGES }
      : { label: "数据集", icon: "table", pages: DATA_PAGES.slice(0, 1) },
  ];
  return (
    <ConsoleFrame
      app="report"
      title="报表平台"
      icon="chart"
      home={{ href: "/" }}
      menus={menus}
      user={{ name: me.name, detail: me.manager ? "报表管理员" : undefined }}
      bare={!inData}
    >
      {children}
    </ConsoleFrame>
  );
}
