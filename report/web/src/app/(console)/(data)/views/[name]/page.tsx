"use client";

import { usePathParams } from "@atlas/site";
import { ViewPage } from "@atlas/views-ui";

import { NeedRole } from "@/components/Refused";
import { t } from "@/i18n";
import { ENDPOINT } from "@/lib/api";
import { useCreateDataset } from "@/lib/create";
import { useMe } from "@/lib/hooks";

export default function Page() {
  const { name } = usePathParams("/views/[name]");
  const { data: me } = useMe();
  const create = useCreateDataset();
  return (
    <NeedRole title={t("origin.view")}>
      <ViewPage key={name} endpoint={ENDPOINT} name={name} platform={!!me?.platform} create={create} />
    </NeedRole>
  );
}
