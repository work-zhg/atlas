"use client";

import { PageHead } from "@atlas/ui";
import { Card } from "antd";

import { t } from "@/i18n";
import { SETTINGS_MANAGE } from "@/api/tenant-settings";
import { PageFrame } from "@/components/PageFrame";
import { InstructionEditor } from "@/features/me/InstructionEditor";
import { CapacityCard } from "@/features/settings/CapacityCard";
import { DefaultAgentCard } from "@/features/settings/DefaultAgentCard";
import { ServiceModelsCard } from "@/features/settings/ServiceModelsCard";
import { can, useMe } from "@/lib/session";

export default function Page() {
  const { data: me } = useMe();
  const canManage = can(me, SETTINGS_MANAGE);
  return (
    <PageFrame
      head={<PageHead title={t("settings.title")} />}
      bodyStyle={{ maxWidth: 900, display: "flex", flexDirection: "column", gap: 16 }}
    >
      <CapacityCard />
      <DefaultAgentCard canManage={canManage} />
      <Card>
        <div style={{ fontWeight: 600 }}>{t("settings.instructions")}</div>
        <div style={{ fontSize: 13, color: "var(--fg-3)", margin: "2px 0 12px" }}>
          {t("settings.instructionsHint")}
        </div>
        <InstructionEditor
          scope="tenant"
          placeholder={t("settings.instructionsExample")}
          hint={t("settings.nextTurn")}
        />
      </Card>
      <ServiceModelsCard canManage={canManage} />
    </PageFrame>
  );
}
