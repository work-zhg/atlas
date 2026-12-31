"use client";

import { PageHead } from "@atlas/ui";
import { Suspense } from "react";

import { t } from "@/i18n";
import { DataList, DataTypeGrants } from "@/components/data";
import { useCan } from "@/lib/session";

export default function DataPage() {
  const all = useCan()("data:view");
  return (
    <>
      <PageHead title={t("data.title")} sub={t("data.about")} />
      {all && <DataTypeGrants />}
      <Suspense>
        <DataList all={all} />
      </Suspense>
    </>
  );
}
