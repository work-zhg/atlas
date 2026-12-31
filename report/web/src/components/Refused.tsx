"use client";

import { PageHead } from "@atlas/ui";
import { Result, Spin } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";

export function Refused({ title, back, why }: { title: ReactNode; back?: string; why: ReactNode }) {
  return (
    <>
      <PageHead back={back} title={title} />
      <Result status="403" title={t("common.noAccess")} subTitle={why} />
    </>
  );
}

export function NeedRole({ title, back, children }: { title: string; back?: string; children: ReactNode }) {
  const { data: me } = useMe();
  if (!me) return <Spin style={{ display: "block", marginTop: 120 }} />;
  return me.manager ? children : <Refused title={title} back={back} why={t("gate.needRole")} />;
}
