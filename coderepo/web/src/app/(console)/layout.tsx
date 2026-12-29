"use client";

import { errorText } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Result, Spin } from "antd";
import { useEffect, type ReactNode } from "react";

import { t } from "@/i18n";
import { Shell } from "@/components/Shell";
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
        title={t("gate.notOpened")}
        subTitle={
          <>
            {errorText(error)}
            <br />
            {t("gate.askToOpen")}
          </>
        }
        extra={<a onClick={() => void logout()}>{t("gate.otherAccount")}</a>}
      />
    );
  }
  if (error && !unauth) return <Result status="error" title={t("gate.cantOpen")} subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <Shell me={me}>{children}</Shell>;
}
