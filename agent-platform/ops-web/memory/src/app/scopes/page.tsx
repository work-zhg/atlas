"use client";

import { day, NO_WRITE, useAccess } from "@atlas/ops-ui";
import { DataTable, ErrorBox, FormDrawer, Icon, NameCell, PageHead, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Form, Input, Select, Switch, Tag } from "antd";
import { useState } from "react";

import { memory, SYSTEM } from "@/lib/api";
import type { MemoryScope } from "@/lib/types";

const KEY = ["scopes"];

export default function ScopesPage() {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(SYSTEM));
  const hint = admin ? undefined : NO_WRITE;
  const q = useQuery({ queryKey: KEY, queryFn: () => memory.get("/scopes") });
  const [edit, setEdit] = useState<MemoryScope | "new" | null>(null);

  return (
    <>
      <PageHead
        title="记忆作用域"
        extra={
          <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setEdit("new")}>
            新建作用域
          </Button>
        }
      />
      <DataTable<MemoryScope>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={q.data?.data}
        empty="暂无作用域"
        onOpen={setEdit}
        columns={[
          { title: "作用域", minWidth: 220, render: (_, s) => <NameCell name={s.description || s.code} sub={s.description ? s.code : undefined} mono /> },
          {
            title: "隔离维度",
            minWidth: 180,
            render: (_, s) => (
              <span className="ops-tags">
                {s.key_fields.map((f) => (
                  <Tag key={f} className="ops-mono">
                    {f}
                  </Tag>
                ))}
              </span>
            ),
          },
          { title: "数据权限校验", width: 220, render: (_, s) => (s.check_permission ? s.data_code || "已开启" : "未开启") },
          { title: "更新日期", width: 130, render: (_, s) => day(s.updated_at) },
          {
            title: "操作",
            width: 80,
            render: (_, s) => <RowActions items={[{ key: "edit", label: admin ? "编辑" : "查看", primary: true, onClick: () => setEdit(s) }]} />,
          },
        ]}
      />
      {edit && <ScopeDrawer scope={edit === "new" ? null : edit} admin={admin} onClose={() => setEdit(null)} />}
    </>
  );
}

interface ScopeForm {
  code: string;
  description?: string;
  key_fields: string[];
  check_permission: boolean;
  data_code?: string | null;
}

function ScopeDrawer({ scope, admin, onClose }: { scope: MemoryScope | null; admin: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<ScopeForm>();
  const checking = Form.useWatch("check_permission", form) ?? scope?.check_permission;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(v: ScopeForm) {
    const body = { description: v.description ?? "", check_permission: v.check_permission, data_code: v.data_code || null };
    setBusy(true);
    try {
      if (scope) await memory.patch(`/scopes/${scope.code}`, body);
      else await memory.post("/scopes", { ...body, code: v.code, key_fields: v.key_fields });
      await qc.invalidateQueries({ queryKey: KEY });
      message.success("已保存");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={scope ? "编辑作用域" : "新建作用域"}
      busy={busy}
      disabled={!admin}
      hint={admin ? undefined : NO_WRITE}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <ErrorBox error={error} />
      <Form form={form} layout="vertical" disabled={!admin} initialValues={scope ?? { check_permission: false, key_fields: [] }} onFinish={(v) => void submit(v)}>
        <div className="ops-cols-2">
          <Form.Item name="description" label="名称">
            <Input />
          </Form.Item>
          <Form.Item name="code" label="编码" rules={[{ required: true, message: "请输入编码" }]}>
            <Input className="ops-mono" disabled={!admin || !!scope} placeholder="例如：user_project" />
          </Form.Item>
        </div>
        <Form.Item name="key_fields" label="隔离维度" tooltip="创建后不可修改" rules={[{ required: true, message: "请输入隔离维度" }]}>
          <Select mode="tags" open={false} suffixIcon={null} disabled={!admin || !!scope} tokenSeparators={[",", "，", " "]} placeholder="例如：uid，输入后按回车添加" />
        </Form.Item>
        <Form.Item name="check_permission" label="校验数据权限" valuePropName="checked">
          <Switch />
        </Form.Item>
        {checking && (
          <Form.Item name="data_code" label="数据编码" tooltip="留空时按作用域编码自动生成">
            <Input className="ops-mono" placeholder="自动生成" />
          </Form.Item>
        )}
      </Form>
    </FormDrawer>
  );
}
