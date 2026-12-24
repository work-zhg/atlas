"use client";

/**
 * 一个实例下的页面。实例连接失败时每页顶部都提示：项目、成员、公钥都是从实例现取的，连不上就看不到。
 */
import { Alert, Result, Spin } from "antd";
import { ErrorBox } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import Link from "next/link";
import type { ReactNode } from "react";

import { useCurrentInstance } from "@/lib/session";

export default function InstanceLayout({ children }: { children: ReactNode }) {
  const { instance, loading, error, retry } = useCurrentInstance();
  if (loading) return <Spin style={{ display: "block", marginTop: 120 }} />;
  if (error) return <ErrorBox error={error} onRetry={retry} />;
  if (!instance) {
    return <Result status="404" title="没有这个实例" extra={<Link href="/">回到首页</Link>} />;
  }
  return (
    <>
      {instance.health !== "ok" && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={`${instance.name} ${instance.health_text}${instance.health_reason ? `：${instance.health_reason}` : ""}`}
          description={
            atLeast(instance.level, "OWNER")
              ? "项目、成员、公钥都是从实例现取的，连不上就看不到。在顶栏实例切换器里打开「当前实例设置」换令牌后恢复。"
              : "项目、成员、公钥都是从实例现取的，连不上就看不到。请联系实例管理员更新令牌。"
          }
        />
      )}
      {children}
    </>
  );
}
