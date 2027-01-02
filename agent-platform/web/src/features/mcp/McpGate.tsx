"use client";

import { ErrorBox, NoAccessPage } from "@atlas/ui";
import { Skeleton } from "antd";
import type { ReactNode } from "react";

import { type GwMe, useGwMe } from "@/api/mcp-gateway";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";

export function McpGate({ children }: { children: (me: GwMe) => ReactNode }) {
  const meQ = useGwMe();
  if (meQ.data) return <>{children(meQ.data)}</>;
  return (
    <PageFrame>
      {meQ.error ? <ErrorBox error={meQ.error} onRetry={() => void meQ.refetch()} /> : <Skeleton active paragraph={{ rows: 6 }} />}
    </PageFrame>
  );
}

export function ManagerGate({ children }: { children: ReactNode }) {
  return <McpGate>{(me) => (me.can_manage ? children : <NoAccessPage>{t("mcp.managersOnly")}</NoAccessPage>)}</McpGate>;
}
