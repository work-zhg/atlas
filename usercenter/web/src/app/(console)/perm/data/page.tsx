"use client";

import { PageHead } from "@atlas/ui";
import { t } from "@/i18n";
import { DataList, DataTypeGrants } from "@/components/data";

export default function AllDataPage() {
  return (
    <>
      <PageHead title={t("data.title")} sub={t("data.about")} />
      <DataTypeGrants />
      <DataList />
    </>
  );
}
