"use client";

import { errorText, type RowAction } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Form, Input, Modal } from "antd";
import { useState } from "react";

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
      if (result.ok) message.success(`「${m.display_name}」连接正常`);
      else modal.error({ title: m.display_name, icon: null, content: <ProbeAlert result={result} />, okText: "关闭" });
    } catch (e) {
      message.error(errorText(e));
    }
    setTesting(null);
    await qc.invalidateQueries({ queryKey: MODELS });
  }

  const remove = (m: OpsMarketModel) =>
    modal.confirm({
      title: `删除「${m.display_name}」？`,
      content: "删除后不可恢复。已有企业添加的模型不可删除，请改用下架。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act(() => gateway.del(`/market/models/${m.id}`), "已删除"),
    });

  const items = (m: OpsMarketModel): (RowAction | false)[] => {
    const open = (kind: Dialog["kind"]) => () => setDialog({ kind, model: m });
    const base = { disabled: !can.write, hint: can.writeHint };
    return [
      { key: "edit", label: "编辑", primary: true, ...base, onClick: open("edit") },
      { key: "test", label: "测试", primary: true, ...base, loading: testing === m.id, onClick: () => void test(m) },
      m.status === "listed" && { key: "offer", label: "添加到企业", ...base, onClick: open("offer") },
      { key: "key", label: "更换 API Key", ...base, onClick: open("key") },
      m.status === "delisted" && {
        key: "relist",
        label: "上架",
        ...base,
        onClick: () => void act(() => gateway.post(`/market/models/${m.id}/relist`), "已上架"),
      },
      m.status === "disabled" && {
        key: "enable",
        label: "启用",
        ...base,
        onClick: () => void act(() => gateway.post(`/market/models/${m.id}/enable`), "已启用"),
      },
      m.status === "listed" && { key: "delist", label: "下架", danger: true, ...base, onClick: open("delist") },
      m.status !== "disabled" && { key: "disable", label: "停用", danger: true, ...base, onClick: open("disable") },
      { key: "remove", label: "删除", danger: true, disabled: !can.owner, hint: can.ownerHint, onClick: () => remove(m) },
    ];
  };

  const m = dialog?.model;
  const element = m && (
    <>
      {dialog.kind === "edit" && <ModelForm model={m} onClose={close} />}
      {dialog.kind === "offer" && <OfferModal model={m} onClose={close} />}
      {dialog.kind === "key" && (
        <OneField
          title="更换 API Key"
          label="API Key"
          required
          secret
          okText="更换"
          onClose={close}
          onSubmit={(secret) => act(() => gateway.patch(`/market/models/${m.id}`, { secret }), "API Key 已更换")}
        />
      )}
      {dialog.kind === "delist" && (
        <OneField
          title={`下架「${m.display_name}」？`}
          note="下架后，企业无法再添加该模型，已添加的不受影响。"
          label="下架原因"
          tooltip="企业可见"
          okText="下架"
          danger
          onClose={close}
          onSubmit={(reason) => act(() => gateway.post(`/market/models/${m.id}/delist`, { reason }), "已下架")}
        />
      )}
      {dialog.kind === "disable" && (
        <OneField
          title={`停用「${m.display_name}」？`}
          note="停用后，所有企业立即无法使用该模型，正在使用的智能体将调用失败。"
          label={`输入模型 ID「${m.name}」以确认`}
          match={m.name}
          required
          okText="停用"
          danger
          onClose={close}
          onSubmit={() => act(() => gateway.post(`/market/models/${m.id}/disable`), "已停用")}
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
