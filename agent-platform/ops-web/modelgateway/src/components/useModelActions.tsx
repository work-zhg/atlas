"use client";

import { errorText, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { gateway, MODELS, useAct, useCan } from "@/lib/api";
import type { OpsMarketModel } from "@/lib/types";

import { ModelForm } from "./ModelForm";
import { OfferModal } from "./OfferModal";
import { ProbeAlert } from "./tags";

type Dialog = { kind: "edit" | "offer" | "key" | "delist" | "disable"; model: OpsMarketModel };

export function useModelActions() {
  const can = useCan();
  const act = useAct(MODELS);
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [testing, setTesting] = useState<string | null>(null);
  const close = () => setDialog(null);

  async function test(m: OpsMarketModel) {
    setTesting(m.id);
    try {
      const result = await gateway.post(`/market/models/${m.id}/probe`);
      if (result.ok) message.success(t("probe.okNamed", { name: m.display_name }));
      else modal.error({ title: m.display_name, icon: null, content: <ProbeAlert result={result} />, okText: t("common.close") });
    } catch (e) {
      message.error(errorText(e));
    }
    setTesting(null);
    await qc.invalidateQueries({ queryKey: MODELS });
  }

  const remove = (m: OpsMarketModel) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: m.display_name }),
      content: t("action.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () => act(() => gateway.del(`/market/models/${m.id}`), t("common.deleted")),
    });

  const items = (m: OpsMarketModel): (RowAction | false)[] => {
    const open = (kind: Dialog["kind"]) => () => setDialog({ kind, model: m });
    const base = { disabled: !can.write, hint: can.writeHint };
    return [
      { key: "edit", label: t("common.edit"), primary: true, ...base, onClick: open("edit") },
      { key: "test", label: t("action.test"), primary: true, ...base, loading: testing === m.id, onClick: () => void test(m) },
      m.status === "listed" && { key: "offer", label: t("action.addToOrgs"), ...base, onClick: open("offer") },
      { key: "key", label: t("action.replaceKey"), ...base, onClick: open("key") },
      m.status === "delisted" && {
        key: "relist",
        label: t("form.list"),
        ...base,
        onClick: () => void act(() => gateway.post(`/market/models/${m.id}/relist`), t("market.listed")),
      },
      m.status === "disabled" && {
        key: "enable",
        label: t("common.enable"),
        ...base,
        onClick: () => void act(() => gateway.post(`/market/models/${m.id}/enable`), t("common.enabled")),
      },
      m.status === "listed" && { key: "delist", label: t("action.delist"), danger: true, ...base, onClick: open("delist") },
      m.status !== "disabled" && { key: "disable", label: t("common.disable"), danger: true, ...base, onClick: open("disable") },
      { key: "remove", label: t("common.delete"), danger: true, disabled: !can.owner, hint: can.ownerHint, onClick: () => remove(m) },
    ];
  };

  const m = dialog?.model;
  const element = m && (
    <>
      {dialog.kind === "edit" && <ModelForm model={m} onClose={close} />}
      {dialog.kind === "offer" && <OfferModal model={m} onClose={close} />}
      {dialog.kind === "key" && (
        <OneField
          title={t("action.replaceKey")}
          label="API Key"
          required
          secret
          okText={t("common.replace")}
          onClose={close}
          onSubmit={(secret) => act(() => gateway.patch(`/market/models/${m.id}`, { secret }), t("action.keyReplaced"))}
        />
      )}
      {dialog.kind === "delist" && (
        <OneField
          title={t("action.confirmDelist", { name: m.display_name })}
          note={t("action.delistNote")}
          label={t("action.delistReason")}
          tooltip={t("action.visibleToOrgs")}
          okText={t("action.delist")}
          danger
          onClose={close}
          onSubmit={(reason) => act(() => gateway.post(`/market/models/${m.id}/delist`, { reason }), t("market.delisted"))}
        />
      )}
      {dialog.kind === "disable" && (
        <OneField
          title={t("common.confirmDisable", { name: m.display_name })}
          note={t("action.disableWarning")}
          label={t("action.typeToConfirm", { name: m.name })}
          match={m.name}
          required
          okText={t("common.disable")}
          danger
          onClose={close}
          onSubmit={() => act(() => gateway.post(`/market/models/${m.id}/disable`), t("common.disabled"))}
        />
      )}
    </>
  );

  return { items, element };
}

function OneField({
  title,
  note,
  label,
  tooltip,
  required,
  match,
  secret,
  danger,
  okText,
  onSubmit,
  onClose,
}: {
  title: string;
  note?: string;
  label: string;
  tooltip?: string;
  required?: boolean;
  match?: string;
  secret?: boolean;
  danger?: boolean;
  okText: string;
  onSubmit: (value: string) => Promise<boolean>;
  onClose: () => void;
}) {
  const [form] = Form.useForm<{ value?: string }>();
  const typed = (Form.useWatch("value", form) ?? "").trim();
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={title}
      okText={okText}
      okButtonProps={{ danger, disabled: match ? typed !== match : required && !typed }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
    >
      {note && <p>{note}</p>}
      <Form
        form={form}
        layout="vertical"
        autoComplete="off"
        onFinish={async (v) => {
          setBusy(true);
          const ok = await onSubmit((v.value ?? "").trim());
          setBusy(false);
          if (ok) onClose();
        }}
      >
        <Form.Item name="value" label={label} tooltip={tooltip}>
          {secret ? <Input.Password autoComplete="new-password" /> : <Input maxLength={200} />}
        </Form.Item>
      </Form>
    </Modal>
  );
}
