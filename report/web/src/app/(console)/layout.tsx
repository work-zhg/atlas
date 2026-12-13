"use client";

/**
 * report-ui：登录统一在用户中心。没登录（401，刷新也不行）→ 整页跳统一登录页；
 * 没开通报表平台（403 APP_FORBIDDEN）→ 说明怎么开通。
 */
import { Result, Spin } from "antd";
import { useEffect, type ReactNode } from "react";

import { errorText } from "@/components/common";
import { Shell } from "@/components/Shell";
import { ApiError, loginUrl, logout } from "@/lib/api";
import { useMe } from "@/lib/hooks";

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  const { data: me, error } = useMe();
  const unauth = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (unauth) window.location.assign(loginUrl());
  }, [unauth]);

  if (error instanceof ApiError && error.status === 403) {
    return (
      <Result
        status="403"
        title="你还没有开通报表平台"
        subTitle={
          <>
            {errorText(error)}
            <br />
            请企业管理员在用户中心为你开通「报表平台」应用。
          </>
        }
        extra={<a onClick={() => void logout()}>换个账号登录</a>}
      />
    );
  }
  if (error && !unauth) return <Result status="error" title="打不开报表平台" subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <Shell me={me}>{children}</Shell>;
}
