"use client";

import { errorText, RowActions } from "@atlas/ui";
import { App as AntdApp, Card, Modal, Select, Skeleton, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useMgKeyAdminActions, useMgKeys, useMgMe, useMgModels } from "@/api/model-gateway";
import { type ServiceModel, useServiceModelActions, useServiceModels } from "@/api/tenant-settings";

function Status({ row }: { row: ServiceModel }) {
  if (!row.ready) return <Tag color="orange">{row.model ? t("serviceModel.unusable") : t("common.notConfigured")}</Tag>;
  return row.model ? <Tag color="green">{t("route.ok")}</Tag> : <Tag>{t("serviceModel.fromDeployment")}</Tag>;
}

function EditModal({ row, onClose }: { row: ServiceModel; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const modelsQ = useMgModels();
  const { default_client_type: type, default_client_code: code } = row;
  const keysQ = useMgKeys({ key_type: "client", client_type: type, q: code, limit: 20, offset: 0 });
  const keyActions = useMgKeyAdminActions();
  const { set } = useServiceModelActions();
  const [model, setModel] = useState<string | undefined>(row.model ?? undefined);
  const [busy, setBusy] = useState(false);
  const models = (modelsQ.data ?? []).filter((m) => m.caps.interfaces.includes("chat") && m.enabled);

  const save = async () => {
    if (!model) return;
    setBusy(true);
    try {
      const key = (keysQ.data?.data ?? []).find((k) => k.client_code === code);
      if (!key) {
        await keyActions.createClient.mutateAsync({
          client_type: type,
          client_code: code,
          name: row.name,
          label: "",
          models: [model],
          monthly_budget: null,
          rpm: null,
          expires_at: null,
        });
      } else if (!key.models.some((m) => m.name === model)) {
        await keyActions.update.mutateAsync({ id: key.id, body: { models: [...key.models.map((m) => m.name), model] } });
      }
      await set.mutateAsync({ purpose: row.purpose, client_type: type, client_code: code, model });
      message.success(t("serviceModel.changed", { name: row.name, model }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      title={t("serviceModel.which", { name: row.name })}
      okText={t("common.save")}
      cancelText={t("common.cancel")}
      confirmLoading={busy}
      okButtonProps={{ disabled: !model || keysQ.isPending }}
      onCancel={onClose}
      onOk={() => void save()}
    >
      <p style={{ color: "var(--fg-2)", marginTop: 0 }}>
        {t("serviceModel.keyNote", { type, code })}
      </p>
      <Select
        style={{ width: "100%" }}
        placeholder={t("serviceModel.choose")}
        loading={modelsQ.isPending}
        value={model}
        onChange={setModel}
        options={models.map((m) => ({ value: m.name, label: m.display_name || m.name }))}
        notFoundContent={t("serviceModel.noChatModels")}
      />
    </Modal>
  );
}

export function ServiceModelsCard({ canManage }: { canManage: boolean }) {
  const { message, modal } = AntdApp.useApp();
  const { data: mg } = useMgMe();
  const q = useServiceModels(canManage);
  const { clear } = useServiceModelActions();
  const [editing, setEditing] = useState<ServiceModel>();
  const canAssign = !!mg?.can_manage;

  const confirmClear = (row: ServiceModel) =>
    modal.confirm({
      title: t("serviceModel.confirmClear", { name: row.name }),
      content: t("serviceModel.clearNote", { without: row.without }),
      okText: t("serviceModel.clear"),
      okButtonProps: { danger: true },
      onOk: () =>
        clear.mutateAsync(row.purpose).then(
          () => message.success(t("serviceModel.cleared")),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <Card>
      <div style={{ fontWeight: 600 }}>{t("serviceModel.title")}</div>
      <div style={{ fontSize: 13, color: "var(--fg-3)", margin: "2px 0 8px" }}>
        {t("serviceModel.hint")}
      </div>
      {!canManage ? (
        <div style={{ color: "var(--fg-3)" }}>{t("serviceModel.adminNeeded")}</div>
      ) : q.isPending ? (
        <Skeleton active paragraph={{ rows: 3 }} />
      ) : (
        (q.data ?? []).map((row) => (
          <div key={row.purpose} style={{ display: "flex", alignItems: "center", gap: 12, padding: "12px 0", borderTop: "1px solid var(--line)" }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <span style={{ fontWeight: 600 }}>{row.name}</span>
                <Status row={row} />
              </div>
              <div style={{ fontSize: 12.5, color: "var(--fg-3)", marginTop: 2 }}>
                {row.model ? (
                  <>
                    {row.model}
                    <span style={{ fontFamily: "var(--mono)", marginLeft: 8 }}>
                      {row.client_type}:{row.client_code}
                    </span>
                  </>
                ) : (
                  t("serviceModel.notSet", { without: row.without })
                )}
              </div>
              {row.problem && row.model && <div style={{ fontSize: 12.5, color: "var(--warning)", marginTop: 2 }}>{row.problem}</div>}
            </div>
            <RowActions
              items={[
                {
                  key: "edit",
                  label: row.model ? t("common.replace") : t("common.settings"),
                  primary: true,
                  disabled: !canAssign,
                  hint: canAssign ? undefined : t("serviceModel.modelAdminNeeded"),
                  onClick: () => setEditing(row),
                },
                !!row.model && { key: "clear", label: t("serviceModel.clear"), danger: true, onClick: () => confirmClear(row) },
              ]}
            />
          </div>
        ))
      )}
      {editing && <EditModal row={editing} onClose={() => setEditing(undefined)} />}
    </Card>
  );
}
