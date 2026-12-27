"use client";

import type { AppCreate } from "@atlas/api-types/usercenter";
import { type AppInfo, CopyAll, NO_OWNER, NO_WRITE, OnceBox, uc, UC, useAccess } from "@atlas/ops-ui";
import { errorText, type RowAction } from "@atlas/ui";
import { App, Button, Modal } from "antd";
import { useState } from "react";

import { useAct } from "@/lib/act";

import { appFields } from "./appForm";
import { FieldsDrawer } from "./FieldsDrawer";

export function SecretModal({ rows, onClose }: { rows: [string, string][]; onClose: () => void }) {
  return (
    <Modal
      open
      title="应用凭据"
      maskClosable={false}
      onCancel={onClose}
      footer={
        <>
          <CopyAll rows={rows} />
          <Button type="primary" onClick={onClose}>
            完成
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
          { key: "edit", label: "编辑", primary: true, disabled: !admin, hint, onClick: () => setEditing(a) },
          !a.is_platform && {
            key: "rotate",
            label: "重置 App Secret",
            disabled: !owner,
            hint: owner ? undefined : NO_OWNER,
            onClick: () =>
              modal.confirm({
                title: `重置「${a.name}」的 App Secret？`,
                content: "重置后，原 App Secret 立即失效。",
                okText: "重置",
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
                label: "停用",
                danger: true,
                disabled: !admin,
                hint,
                onClick: () =>
                  modal.confirm({
                    title: `停用「${a.name}」？`,
                    content: "停用后，所有企业都无法访问该应用，已有授权保留。",
                    okText: "停用",
                    okButtonProps: { danger: true },
                    onOk: () => act(() => uc.post(`/apps/${a.id}/disable`), "已停用", keys(a)),
                  }),
              }
            : {
                key: "enable",
                label: "启用",
                disabled: !admin,
                hint,
                onClick: () => void act(() => uc.post(`/apps/${a.id}/enable`), "已启用", keys(a)),
              },
        ];

  return {
    admin,
    items,
    element: (
      <>
        {editing && (
          <FieldsDrawer<AppCreate>
            title="编辑应用"
            initial={editing}
            fields={appFields(editing.is_platform)}
            onClose={() => setEditing(null)}
            onSubmit={(v) => act(() => uc.patch(`/apps/${editing.id}`, { ...v, version: editing.version }), "已保存", keys(editing))}
          />
        )}
        {secret && <SecretModal rows={[["App Secret", secret]]} onClose={() => setSecret(null)} />}
      </>
    ),
  };
}
