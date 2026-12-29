"use client";

import { Button, Result } from "antd";
import Link from "next/link";
import type { ReactNode } from "react";

import { t } from "./i18n";

export function NoAccessPage({ children }: { children?: ReactNode }) {
  return (
    <Result
      status="403"
      title={t("access.denied")}
      subTitle={children ?? t("access.askAdmin")}
      extra={
        <Link href="/">
          <Button type="primary">{t("common.backToHome")}</Button>
        </Link>
      }
      style={{ margin: "auto" }}
    />
  );
}
