"use client";

import { errorText } from "@atlas/ui";
import { ApiError, loginUrl, logout } from "@atlas/web-core";
import { Result, Spin } from "antd";
import { useEffect, type ReactNode } from "react";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";

import { Shell } from "./Shell";

export function Gate({ children }: { children: ReactNode }) {
  const { data: me, error } = useMe();
  const unauth = error instanceof ApiError && error.status === 401;
  const refused = (error instanceof ApiError && error.status === 403) || (me && !me.configures);

  useEffect(() => {
    if (unauth) window.location.assign(loginUrl());
  }, [unauth]);

  if (refused) {
    return (
      <Result
        status="403"
        title={t("gate.noAccess")}
        subTitle={t("gate.askAdmin")}
        extra={<a onClick={() => void logout()}>{t("common.switchAccount")}</a>}
      />
    );
  }
  if (error && !me && !unauth) return <Result status="error" title={t("common.loadFailed")} subTitle={errorText(error)} />;
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return <Shell me={me}>{children}</Shell>;
}
