"use client";

import { PageHead } from "@atlas/ui";
import { Tabs } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { t } from "@/i18n";
import { PageFrame } from "@/components/PageFrame";
import { BrowserLogins } from "@/features/me/BrowserLogins";
import { InstructionEditor } from "@/features/me/InstructionEditor";
import { MemoryPage } from "@/features/memory/MemoryPage";
import { NotificationSettings } from "@/features/notifications/NotificationSettings";

function Personalize() {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab = asked === "instructions" || asked === "logins" || asked === "notifications" ? asked : "memory";
  useEffect(() => {
    if (asked === "credentials") router.replace("/credentials");
  }, [asked, router]);
  return (
    <PageFrame head={<PageHead title={t("me.personalization")} />}>
      <Tabs
        activeKey={tab}
        onChange={(k) => router.replace(k === "memory" ? "/me" : `/me?tab=${k}`)}
        items={[
          { key: "memory", label: t("me.memory"), children: <MemoryPage /> },
          {
            key: "instructions",
            label: t("me.instructions"),
            children: (
              <div style={{ maxWidth: 760 }}>
                <p style={{ margin: "0 0 10px", fontWeight: 600, color: "var(--fg-2)" }}>
                  {t("me.instructionsHint")}
                </p>
                <InstructionEditor
                  scope="me"
                  placeholder={t("me.instructionsExample")}
                  hint={t("me.instructionsScope")}
                />
              </div>
            ),
          },
          { key: "logins", label: t("me.logins"), children: <BrowserLogins /> },
          { key: "notifications", label: t("notify.settings"), children: <NotificationSettings /> },
        ]}
      />
    </PageFrame>
  );
}

export default function Page() {
  return (
    <Suspense>
      <Personalize />
    </Suspense>
  );
}
