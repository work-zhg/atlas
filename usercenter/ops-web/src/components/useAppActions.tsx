"use client";

import type { AppCreate } from "@atlas/api-types/usercenter";
import { type AppInfo, CopyAll, NO_OWNER, NO_WRITE, OnceBox, uc, UC, useAccess } from "@atlas/ops-ui";
import { errorText, type RowAction } from "@atlas/ui";
import { App, Button, Modal } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { editable } from "@/lib/names";

import { appFields } from "./appForm";
import { FieldsDrawer } from "./FieldsDrawer";

export function SecretModal({ rows, onClose }: { rows: [string, string][]; onClose: () => void }) {
  return (
    <Modal
      open
      title={t("app.credential")}
      maskClosable={false}
      onCancel={onClose}
      footer={
        <>
          <CopyAll rows={rows} />
          <Button type="primary" onClick={onClose}>
            {t("app.done")}
          </Button>
        </>
      }
    >
      <OnceBox rows={rows} />
    </Modal>
  );
}

export function useAppActions() {
  const acc = useAccess();
  const module = acc.moduleOf(UC);
  const admin = acc.write(module);
  const owner = acc.owner(module);
  const act = useAct();
  const { message, modal } = App.useApp();
  const [editing, setEditing] = useState<AppInfo | null>(null);
  const [secret, setSecret] = useState<string | null>(null);
  const hint = admin ? undefined : NO_WRITE;
  const keys = (a: AppInfo) => [["app", a.id], ["apps"]];

  const items = (a: AppInfo): (RowAction | false)[] =>
    a.is_builtin
      ? []
      : [
          { key: "edit", label: t("common.edit"), primary: true, disabled: !admin, hint, onClick: () => setEditing(a) },
          !a.is_platform && {
            key: "rotate",
            label: t("app.resetSecret"),
            disabled: !owner,
            hint: owner ? undefined : NO_OWNER,
            onClick: () =>
              modal.confirm({
                title: t("app.confirmReset", { name: a.name }),
                content: t("app.resetEffect"),
                okText: t("common.reset"),
                onOk: async () => {
                  try {
                    setSecret((await uc.post(`/apps/${a.id}/rotate-secret`)).app_secret);
                  } catch (e) {
                    message.error(errorText(e));
                  }
                },
              }),
          },
          a.status === "active"
            ? !a.is_platform && {
                key: "disable",
                label: t("common.disable"),
                danger: true,
                disabled: !admin,
                hint,
                onClick: () =>
                  modal.confirm({
                    title: t("common.confirmDisable", { name: a.name }),
                    content: t("app.disableEffect"),
                    okText: t("common.disable"),
                    okButtonProps: { danger: true },
                    onOk: () => act(() => uc.post(`/apps/${a.id}/disable`), t("common.disabled"), keys(a)),
                  }),
              }
            : {
                key: "enable",
                label: t("common.enable"),
                disabled: !admin,
                hint,
                onClick: () => void act(() => uc.post(`/apps/${a.id}/enable`), t("common.enabled"), keys(a)),
              },
        ];

  return {
    admin,
    items,
    element: (
      <>
        {editing && (
          <FieldsDrawer<AppCreate>
            title={t("app.edit")}
            initial={editable(editing)}
            fields={appFields(editing.is_platform)}
            onClose={() => setEditing(null)}
            onSubmit={(v) => act(() => uc.patch(`/apps/${editing.id}`, { ...v, version: editing.version }), t("common.saved"), keys(editing))}
          />
        )}
        {secret && <SecretModal rows={[["App Secret", secret]]} onClose={() => setSecret(null)} />}
      </>
    ),
  };
}
