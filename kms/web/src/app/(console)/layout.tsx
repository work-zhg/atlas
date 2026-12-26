"use client";

import { ConsoleFrame, type ConsoleMenu } from "@atlas/shell-ui";
import { errorText } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Button, Result, Spin } from "antd";
import { type ReactNode, useEffect } from "react";

import { useMe } from "@/lib/session";

const KEYS: ConsoleMenu = { label: "密钥", icon: "key", pages: [{ href: "/keys", label: "密钥", icon: "key" }] };
const AUDIT: ConsoleMenu = { label: "审计", icon: "scroll", pages: [{ href: "/audit", label: "审计", icon: "scroll" }] };

export default function ConsoleLayout({ children }: { children: ReactNode }) {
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
  return (
    <ConsoleFrame app="kms" title="密钥管理" icon="key" home={{ href: "/keys" }} menus={me.can_audit ? [KEYS, AUDIT] : [KEYS]} user={{ name: me.name || me.account }}>
      {children}
    </ConsoleFrame>
  );
}
