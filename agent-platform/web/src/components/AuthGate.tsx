"use client";

import { errorText } from "@atlas/ui";
import { ApiError, goLogin } from "@atlas/web-core";
import { Button, Result, Spin } from "antd";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { t } from "@/i18n";
import { useMe } from "@/lib/session";

const PUBLIC = ["/login"];

export function AuthGate({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const open = PUBLIC.some((p) => pathname === p || pathname.startsWith(`${p}/`));
  const { data, error, isFetching, refetch } = useMe();
  const unauth = error instanceof ApiError && error.status === 401;

  useEffect(() => {
    if (!open && unauth) goLogin();
  }, [open, unauth, pathname]);

  if (open) return <>{children}</>;
  if (data) return <>{children}</>;
  if (error && !unauth)
    return (
      <Result
        status="warning"
        title={t("app.unreachable")}
        subTitle={errorText(error)}
        extra={
          <Button type="primary" loading={isFetching} onClick={() => void refetch()}>
            {t("common.retry")}
          </Button>
        }
        style={{ margin: "80px auto" }}
      />
    );
  return <Spin style={{ display: "block", margin: "120px auto" }} />;
}
