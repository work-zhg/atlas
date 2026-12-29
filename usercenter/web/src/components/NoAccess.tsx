"use client";

import { Button, Result } from "antd";
import Link from "next/link";

import { t } from "@/i18n";
import { itemOf, landingPath } from "@/components/shell/nav";
import type { Me } from "@/lib/types";

export function NoAccess({ me, pathname }: { me: Me; pathname: string }) {
  const label = itemOf(pathname)?.item.label;
  return (
    <Result
      status="403"
      title={label ? t("access.noPage", { label }) : t("access.noThisPage")}
      subTitle={t("access.askWho", { name: me.tenant.name })}
      extra={
        <Link href={landingPath(me)}>
          <Button type="primary">{t("common.backToHome")}</Button>
        </Link>
      }
    />
  );
}
