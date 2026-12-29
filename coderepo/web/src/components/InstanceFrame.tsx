"use client";

import { Alert, Result, Spin } from "antd";
import { ErrorBox } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import Link from "next/link";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { useCurrentInstance } from "@/lib/session";

export function InstanceFrame({ children }: { children: ReactNode }) {
  const { instance, loading, error, retry } = useCurrentInstance();
  if (loading) return <Spin style={{ display: "block", marginTop: 120 }} />;
  if (error) return <ErrorBox error={error} onRetry={retry} />;
  if (!instance) {
    return <Result status="404" title={t("instance.missing")} extra={<Link href="/">{t("common.backToHome")}</Link>} />;
  }
  return (
    <>
      {instance.health !== "ok" && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={`${instance.name} ${instance.health_text}${instance.health_reason ? t("instance.reason", { reason: instance.health_reason }) : ""}`}
          description={
            atLeast(instance.level, "OWNER")
              ? t("instance.fixToken")
              : t("instance.askToken")
          }
        />
      )}
      {children}
    </>
  );
}
