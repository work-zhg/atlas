"use client";

import { errorText } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Result, Spin } from "antd";
import { useEffect, type ReactNode } from "react";

import { useMe } from "@/lib/hooks";

import { Shell } from "./Shell";

export function Gate({ children }: { children: ReactNode }) {
  const { data: me, error } = useMe();
  const unauth = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (unauth) window.location.assign(loginUrl());
  }, [unauth]);

  if (error instanceof ApiError && error.status === 403) {
    return (
      <Result
        status="403"
        title="未开通 Wiki"
        subTitle="请联系企业管理员开通"
        extra={<a onClick={() => void logout()}>切换账号</a>}
      />
    );
  }
  if (error && !unauth) return <Result status="error" title="加载失败" subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <Shell me={me}>{children}</Shell>;
}
