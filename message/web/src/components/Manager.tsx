"use client";

import { Result, Spin } from "antd";
import { Suspense, type ReactNode } from "react";

import { useMe } from "@/lib/hooks";

export function Manager({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  if (!me?.manager) return <Result status="403" title="无访问权限" subTitle="请联系企业管理员在用户中心授权" />;
  return <Suspense fallback={<Spin />}>{children}</Suspense>;
}
