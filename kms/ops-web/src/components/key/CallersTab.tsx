"use client";

import { DataTable, errorText, Icon, ListToolbar, LOCAL_PAGING, RowActions, SearchInput } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, Modal, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { dateTime, OP_OPTIONS } from "@/lib/format";
import { useGates } from "@/lib/access";
import type { KeyDetail, Op } from "@/lib/types";

import { OpTags } from "../common";
import { callerRule } from "../KeyForm";

interface Grant {
  code: string;
  ops: Op[];
}

export function CallersTab({ k }: { k: KeyDetail }) {
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<{ grant: Grant; fresh: boolean } | null>(null);
  const g = useGates().write;
  const lastCall = new Map(k.caller_stats.map((c) => [c.caller, c.last_call]));
  const rows = Object.entries(k.callers).map(([code, ops]): Grant => ({ code, ops }));
  const add = (code: string) => setEditing({ grant: { code, ops: ["encrypt", "decrypt"] }, fresh: true });

  const save = async (callers: KeyDetail["callers"], done: string) => {
    try {
      qc.setQueryData(["key", k.id], await api.put(`/keys/${k.id}/callers`, { callers }));
      void qc.invalidateQueries({ queryKey: ["keys"] });
      message.success(done);
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  };

  const revoke = ({ code }: Grant) =>
    modal.confirm({
      title: t("caller.confirmRevoke", { code }),
      content: t("caller.revokeEffect"),
      okText: t("caller.revoke"),
      cancelText: t("common.close"),
      okButtonProps: { danger: true },
      onOk: () => save(Object.fromEntries(Object.entries(k.callers).filter(([c]) => c !== code)), t("caller.revoked")),
    });

  return (
    <>
      {k.denied_callers.map((d) => (
        <Alert
          key={d.caller}
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("caller.denied", { caller: d.caller, last: dateTime(d.last) })}
          action={
            <Button size="small" disabled={g.disabled} title={g.title} onClick={() => add(d.caller)}>
              {t("caller.authorize")}
            </Button>
          }
        />
      ))}
      <ListToolbar
        extra={
          <Button icon={<Icon name="plus" size={14} />} disabled={g.disabled} title={g.title} onClick={() => add("")}>
            {t("caller.add")}
          </Button>
        }
      >
        <SearchInput value={search} onChange={setSearch} placeholder={t("caller.search")} />
      </ListToolbar>
      <DataTable<Grant>
        rowKey="code"
        dataSource={rows.filter((r) => r.code.includes(search.trim().toLowerCase()))}
        pagination={LOCAL_PAGING}
        empty={search.trim() ? t("caller.noMatch") : t("caller.none")}
        columns={[
          { title: t("common.app"), minWidth: 200, render: (_, r) => <b>{r.code}</b> },
          { title: t("common.permissions"), minWidth: 240, render: (_, r) => <OpTags ops={r.ops} /> },
          { title: t("caller.lastCall"), width: 190, render: (_, r) => dateTime(lastCall.get(r.code)) },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, r) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, disabled: g.disabled, hint: g.title, onClick: () => setEditing({ grant: r, fresh: false }) },
                  { key: "revoke", label: t("caller.revoke"), danger: true, disabled: g.disabled, hint: g.title, onClick: () => revoke(r) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && (
        <GrantModal
          {...editing}
          taken={Object.keys(k.callers)}
          onClose={() => setEditing(null)}
          onSave={(v) => save({ ...k.callers, [v.code.trim()]: v.ops }, editing.fresh ? t("caller.authorized") : t("common.saved"))}
        />
      )}
    </>
  );
}

function GrantModal({ grant, fresh, taken, onSave, onClose }: { grant: Grant; fresh: boolean; taken: string[]; onSave: (v: Grant) => Promise<boolean>; onClose: () => void }) {
  const [form] = Form.useForm<Grant>();
  const [busy, setBusy] = useState(false);
  const submit = async (v: Grant) => {
    setBusy(true);
    const ok = await onSave(v);
    setBusy(false);
    if (ok) onClose();
  };
  return (
    <Modal open title={fresh ? t("caller.add") : t("caller.edit")} okText={t("common.save")} confirmLoading={busy} onOk={() => form.submit()} onCancel={onClose}>
      <Form form={form} layout="vertical" initialValues={grant} onFinish={(v) => void submit(v)}>
        <Form.Item
          name="code"
          label={t("caller.appCode")}
          required
          rules={
            fresh
              ? [callerRule, { validator: (_, code: string) => (taken.includes((code ?? "").trim()) ? Promise.reject(new Error(t("caller.taken"))) : Promise.resolve()) }]
              : []
          }
        >
          <Input disabled={!fresh} placeholder={t("caller.codeExample")} />
        </Form.Item>
        <Form.Item name="ops" label={t("common.permissions")} rules={[{ required: true, message: t("caller.enterPermissions") }]}>
          <Select mode="multiple" options={OP_OPTIONS} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
