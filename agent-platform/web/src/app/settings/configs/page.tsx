"use client";

import { PageHead } from "@atlas/ui";
import { AppConfigPanel } from "@atlas/appconfig-ui";

import { t } from "@/i18n";
import { SETTINGS_MANAGE } from "@/api/tenant-settings";
import { PageFrame } from "@/components/PageFrame";
import { API_BASE } from "@/lib/http";
import { can, useMe } from "@/lib/session";

const ENDPOINT = `${API_BASE}/v1/tenant-settings/configs`;

export default function Page() {
  const { data: me } = useMe();
  return (
    <PageFrame head={<PageHead title={t("settings.configs")} />}>
      <AppConfigPanel endpoint={ENDPOINT} readOnly={!can(me, SETTINGS_MANAGE)} />
    </PageFrame>
  );
}
