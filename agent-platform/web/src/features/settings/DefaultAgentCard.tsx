"use client";

import { errorText, Rich } from "@atlas/ui";
import { App as AntdApp, Alert, Button, Card, Modal, Select, Space } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
import { useAgents, useDefaultAgent, useSetDefaultAgent } from "@/api/agents";
import { useModels } from "@/api/meta";
import { useMgMe } from "@/api/model-gateway";
import { avatarBackground, avatarLetter } from "@/features/agents/avatar";
import { seedGeneralAgent, type SeedResult } from "@/features/settings/seedGeneral";
import { useQueryClient } from "@tanstack/react-query";

export function SeedModal({ open, onClose }: { open: boolean; onClose: (r?: SeedResult) => void }) {
  const { message } = AntdApp.useApp();
  const modelsQ = useModels();
  const { data: mg } = useMgMe();
  const models = (modelsQ.data?.data ?? []).filter((m) => m.selectable !== false);
  const [model, setModel] = useState<string>();
  const [busy, setBusy] = useState(false);
  const picked = model ?? (models.find((m) => m.is_available) ?? models[0])?.model;
  return (
    <Modal
      open={open}
      title={t("defaultAgent.createAssistant")}
      okText={t("defaultAgent.createAndSet")}
      cancelText={t("common.cancel")}
      confirmLoading={busy}
      okButtonProps={{ disabled: !picked }}
      onCancel={() => onClose()}
      onOk={async () => {
        if (!picked) return;
        setBusy(true);
        try {
          onClose(await seedGeneralAgent(picked, !!mg?.can_manage));
        } catch (e) {
          message.error(errorText(e));
        } finally {
          setBusy(false);
        }
      }}
    >
      <p style={{ color: "var(--fg-2)", marginTop: 0 }}>
        {t("defaultAgent.createHint")}
      </p>
      <div style={{ fontWeight: 600, margin: "12px 0 6px" }}>{t("common.model")}</div>
      <Select
        style={{ width: "100%" }}
        loading={modelsQ.isPending}
        value={picked}
        onChange={setModel}
        options={models.map((m) => ({ value: m.model, label: m.display_name || m.model }))}
      />
    </Modal>
  );
}

export function DefaultAgentCard({ canManage }: { canManage: boolean }) {
  const { message } = AntdApp.useApp();
  const qc = useQueryClient();
  const defaultQ = useDefaultAgent();
  const agentsQ = useAgents({ status: "enabled" });
  const setDefault = useSetDefaultAgent();
  const [seeding, setSeeding] = useState(false);
  const [result, setResult] = useState<SeedResult>();
  const current = defaultQ.data;
  const currentModels = useModels({ agentId: current?.id });
  const currentModel = current ? currentModels.data?.data.find((m) => m.model === current.model) : undefined;
  const modelDown = canManage && currentModel !== undefined && !currentModel.is_available;

  return (
    <Card>
      <div style={{ display: "flex", alignItems: "flex-start", gap: 16 }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontWeight: 600 }}>{t("defaultAgent.title")}</div>
          <div style={{ fontSize: 13, color: "var(--fg-3)", marginTop: 2 }}>{t("defaultAgent.hint")}</div>
        </div>
        <Space>
          <Select
            style={{ width: 240 }}
            placeholder={t("picker.choose")}
            loading={agentsQ.isPending || defaultQ.isPending}
            value={current?.id}
            disabled={!canManage}
            allowClear
            onChange={(id?: string) =>
              setDefault.mutate(id ?? null, {
                onSuccess: () => message.success(id ? t("agent.madeDefault") : t("defaultAgent.cleared")),
                onError: (e) => message.error(errorText(e)),
              })
            }
            options={(agentsQ.data?.data ?? []).map((a) => ({
              value: a.id,
              label: (
                <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <span
                    style={{ width: 18, height: 18, borderRadius: 5, background: avatarBackground(a.avatar_key, a.id), color: "#fff", fontSize: 10, fontWeight: 700, display: "inline-grid", placeItems: "center" }}
                  >
                    {avatarLetter(a.name)}
                  </span>
                  {a.name}
                </span>
              ),
            }))}
          />
        </Space>
      </div>
      {modelDown && (
        <Alert
          style={{ marginTop: 16 }}
          type="warning"
          showIcon
          message={t("defaultAgent.modelDown", { name: currentModel?.display_name || current?.model })}
          description={t("defaultAgent.modelDownHint")}
          action={current && <Link href={`/agents/${current.id}`}>{t("defaultAgent.changeModel")}</Link>}
        />
      )}
      {canManage && !defaultQ.isPending && !current && (
        <Alert
          style={{ marginTop: 16 }}
          type="info"
          showIcon
          message={t("defaultAgent.none")}
          description={t("defaultAgent.noneHint")}
          action={
            <Button type="primary" onClick={() => setSeeding(true)}>
              {t("defaultAgent.createAssistant")}
            </Button>
          }
        />
      )}
      {result && (
        <Alert
          style={{ marginTop: 16 }}
          type={result.modelAssigned ? "success" : "warning"}
          showIcon
          message={t("defaultAgent.created", { name: result.name, note: result.madeDefault ? t("defaultAgent.alsoDefault") : "" })}
          description={
            <>
              {!result.sharedToAll && <div>{t("defaultAgent.notShared")}</div>}
              {result.modelAssigned ? (
                <div>
                  <Rich>{t.rich("defaultAgent.ready", { a: (said) => <Link href={`/agents/${result.agentId}`}>{said}</Link> })}</Rich>
                </div>
              ) : (
                <div>
                  {t("defaultAgent.needsModel")}
                </div>
              )}
            </>
          }
        />
      )}
      <SeedModal
        open={seeding}
        onClose={(r) => {
          setSeeding(false);
          if (r) {
            setResult(r);
            void qc.invalidateQueries({ queryKey: ["agents"] });
          }
        }}
      />
    </Card>
  );
}
