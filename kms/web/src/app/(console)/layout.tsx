"use client";

/**
 * kms-ui：登录统一在用户中心。没登录（401，刷新也不行）→ 整页跳统一登录页；
 * 不是系统租户里有「密钥」权限的人（403 NOT_KMS_ADMIN）→ 说明怎么开通。
 */
import { Result, Spin } from "antd";
import { useEffect, type ReactNode } from "react";

import { errorText } from "@/components/common";
import { Shell } from "@/components/Shell";
import { ApiError, loginUrl, logout } from "@/lib/api";
import { useMe } from "@/lib/session";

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
        title="你还没有开通密钥管理"
        subTitle={
          <>
            {errorText(error)}
            <br />
            密钥管理只给用户中心系统租户里的人用：请系统租户的管理员给你授「密钥」数据权限，或内置角色「密钥审计员」。
          </>
        }
        extra={<a onClick={() => void logout()}>换个账号登录</a>}
      />
    );
  }
  if (error && !unauth) return <Result status="error" title="打不开密钥管理" subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <Shell me={me}>{children}</Shell>;
}
