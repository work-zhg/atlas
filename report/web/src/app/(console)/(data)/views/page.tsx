"use client";

import { ViewsPage } from "@atlas/views-ui";

import { NeedRole } from "@/components/Refused";
import { t } from "@/i18n";
import { ENDPOINT } from "@/lib/api";
import { useCreateDataset } from "@/lib/create";
import { useMe } from "@/lib/hooks";

export default function Page() {
  const { data: me } = useMe();
  const create = useCreateDataset();
  return (
    <NeedRole title={t("origin.view")}>
      <ViewsPage endpoint={ENDPOINT} platform={!!me?.platform} create={create} />
    </NeedRole>
  );
}
