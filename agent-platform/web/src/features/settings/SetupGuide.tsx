"use client";

import { Button, Card, Space, Steps } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { useDefaultAgent } from "@/api/agents";
import { useModels } from "@/api/meta";
import { useMgMe } from "@/api/model-gateway";
import { useServiceModels } from "@/api/tenant-settings";
import { SeedModal } from "@/features/settings/DefaultAgentCard";
import { useQueryClient } from "@tanstack/react-query";

export function SetupGuide() {
  const router = useRouter();
  const qc = useQueryClient();
  const { data: mg } = useMgMe();
  const modelsQ = useModels();
  const defaultQ = useDefaultAgent({ waiting: true });
  const serviceQ = useServiceModels();
  const [seeding, setSeeding] = useState(false);

  const defaultId = defaultQ.data?.id;
  useEffect(() => {
    if (defaultId) void qc.invalidateQueries({ queryKey: ["models"] });
  }, [defaultId, qc]);

  const hasModel = (modelsQ.data?.data ?? []).some((m) => m.selectable !== false);
  const hasDefault = !!defaultQ.data;
  const servicesReady = !!serviceQ.data && serviceQ.data.every((s) => s.ready);
  const current = !hasModel ? 0 : !hasDefault ? 1 : servicesReady ? 3 : 2;

  return (
    <Card style={{ width: "100%", maxWidth: 640 }}>
      <div style={{ fontWeight: 600, fontSize: 16 }}>{t("setup.title")}</div>
      <div style={{ fontSize: 13, color: "var(--fg-3)", margin: "4px 0 16px" }}>
        {t("setup.intro")}
      </div>
      <Steps
        direction="vertical"
        size="small"
        current={current}
        items={[
          {
            title: t("setup.model"),
            description: hasModel ? (
              t("setup.modelReady")
            ) : mg?.can_manage ? (
              <>
                <div>{t("setup.modelHint")}</div>
                <Space style={{ marginTop: 8 }}>
                  <Button type="primary" size="small" onClick={() => router.push("/models/market")}>
                    {t("setup.goMarket")}
                  </Button>
                  <Button size="small" onClick={() => router.push("/models/accounts")}>
                    {t("setup.registerOwn")}
                  </Button>
                </Space>
              </>
            ) : (
              t("setup.needsModelAdmin")
            ),
          },
          {
            title: t("setup.agent"),
            description: hasDefault ? (
              t("setup.agentReady", { name: defaultQ.data?.name })
            ) : (
              <>
                <div>{t("setup.agentHint")}</div>
                <Button
                  type={hasModel ? "primary" : "default"}
                  size="small"
                  style={{ marginTop: 8 }}
                  disabled={!hasModel}
                  onClick={() => setSeeding(true)}
                >
                  {t("defaultAgent.createAssistant")}
                </Button>
              </>
            ),
          },
          {
            title: t("setup.serviceModels"),
            description: servicesReady ? (
              t("setup.serviceModelsReady")
            ) : (
              <>
                <div>{t("setup.serviceModelsHint")}</div>
                <Button size="small" style={{ marginTop: 8 }} disabled={!hasModel} onClick={() => router.push("/settings")}>
                  {t("setup.goSettings")}
                </Button>
              </>
            ),
          },
        ]}
      />
      <SeedModal
        open={seeding}
        onClose={(r) => {
          setSeeding(false);
          if (r) void qc.invalidateQueries({ queryKey: ["agents"] });
        }}
      />
    </Card>
  );
}
