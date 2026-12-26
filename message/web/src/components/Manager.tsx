"use client";

import { Result, Spin } from "antd";
import { Suspense, type ReactNode } from "react";

import { useMe } from "@/lib/hooks";

export function Manager({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  if (!me?.manager) return <Result status="403" title="仅消息管理员可访问" />;
  return <Suspense fallback={<Spin />}>{children}</Suspense>;
}
