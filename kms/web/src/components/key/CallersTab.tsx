"use client";

import { DataTable, errorText, Icon, ListToolbar, LOCAL_PAGING, RowActions, SearchInput } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, Modal, Select } from "antd";
import { useState } from "react";

import { api } from "@/lib/api";
import { dateTime, OP_OPTIONS } from "@/lib/format";
import { guard } from "@/lib/session";
import type { KeyDetail, Level, Op } from "@/lib/types";

import { OpTags } from "../common";
import { callerRule } from "../KeyForm";

interface Grant {
  code: string;
  ops: Op[];
}

export function CallersTab({ k, level }: { k: KeyDetail; level: Level }) {
  const qc = useQueryClient();
  const { modal, message } = App.useApp();
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<{ grant: Grant; fresh: boolean } | null>(null);
  const g = guard(level, "WRITE");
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
      title: `取消「${code}」的授权？`,
      content: "取消后，该应用立即不能使用此密钥。",
      okText: "取消授权",
      cancelText: "关闭",
      okButtonProps: { danger: true },
      onOk: () => save(Object.fromEntries(Object.entries(k.callers).filter(([c]) => c !== code)), "已取消授权"),
    });

  return (
    <>
      {k.denied_callers.map((d) => (
        <Alert
          key={d.caller}
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={`应用「${d.caller}」未授权，请求被拒绝（${dateTime(d.last)}）`}
          action={
            <Button size="small" disabled={g.disabled} title={g.title} onClick={() => add(d.caller)}>
              授权
            </Button>
          }
        />
      ))}
      <ListToolbar
        extra={
          <Button icon={<Icon name="plus" size={14} />} disabled={g.disabled} title={g.title} onClick={() => add("")}>
            添加授权
          </Button>
        }
      >
        <SearchInput value={search} onChange={setSearch} placeholder="搜索应用" />
      </ListToolbar>
      <DataTable<Grant>
        rowKey="code"
        dataSource={rows.filter((r) => r.code.includes(search.trim().toLowerCase()))}
        pagination={LOCAL_PAGING}
        empty={search.trim() ? "没有符合条件的应用" : "暂无授权应用"}
        columns={[
          { title: "应用", minWidth: 200, render: (_, r) => <b>{r.code}</b> },
          { title: "权限", minWidth: 240, render: (_, r) => <OpTags ops={r.ops} /> },
          { title: "最近调用", width: 190, render: (_, r) => dateTime(lastCall.get(r.code)) },
          {
            title: "操作",
            width: 110,
            render: (_, r) => (
              <RowActions
                items={[
                  { key: "edit", label: "编辑", primary: true, disabled: g.disabled, hint: g.title, onClick: () => setEditing({ grant: r, fresh: false }) },
                  { key: "revoke", label: "取消授权", danger: true, disabled: g.disabled, hint: g.title, onClick: () => revoke(r) },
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
          onSave={(v) => save({ ...k.callers, [v.code.trim()]: v.ops }, editing.fresh ? "已授权" : "已保存")}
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
    <Modal open title={fresh ? "添加授权" : "编辑授权"} okText="保存" confirmLoading={busy} onOk={() => form.submit()} onCancel={onClose}>
      <Form form={form} layout="vertical" initialValues={grant} onFinish={(v) => void submit(v)}>
        <Form.Item
          name="code"
          label="应用编码"
          required
          rules={
            fresh
              ? [callerRule, { validator: (_, code: string) => (taken.includes((code ?? "").trim()) ? Promise.reject(new Error("该应用已授权")) : Promise.resolve()) }]
              : []
          }
        >
          <Input disabled={!fresh} placeholder="例如：teamflow" />
        </Form.Item>
        <Form.Item name="ops" label="权限" rules={[{ required: true, message: "请选择权限" }]}>
          <Select mode="multiple" options={OP_OPTIONS} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
