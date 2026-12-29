"use client";

import { Result, Spin } from "antd";
import { Suspense, type ReactNode } from "react";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";

export function Manager({ children }: { children: ReactNode }) {
  const { data: me } = useMe();
  if (!me?.manager) return <Result status="403" title={t("common.noAccess")} subTitle={t("gate.askToGrant")} />;
  return <Suspense fallback={<Spin />}>{children}</Suspense>;
}
