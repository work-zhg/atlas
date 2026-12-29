"use client";

import { Button, Result } from "antd";
import Link from "next/link";

import { t } from "./i18n";

export function NotFoundPage() {
  return (
    <Result
      status="404"
      title={t("page.notFound")}
      subTitle={t("page.moved")}
      extra={
        <Link href="/">
          <Button type="primary">{t("common.backToHome")}</Button>
        </Link>
      }
      style={{ margin: "auto" }}
    />
  );
}
