"use client";

import { ErrorBox, NoAccessPage } from "@atlas/ui";
import { Skeleton } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { SETTINGS_MANAGE } from "@/api/tenant-settings";
import { PageFrame } from "@/components/PageFrame";
import { can, useMe } from "@/lib/session";

export default function Layout({ children }: { children: ReactNode }) {
  const { data: me, error, refetch } = useMe();
  if (!me)
    return (
      <PageFrame>
        {error ? <ErrorBox error={error} onRetry={() => void refetch()} /> : <Skeleton active />}
      </PageFrame>
    );
  if (!can(me, SETTINGS_MANAGE)) return <NoAccessPage>{t("settings.adminOnly")}</NoAccessPage>;
  return children;
}
