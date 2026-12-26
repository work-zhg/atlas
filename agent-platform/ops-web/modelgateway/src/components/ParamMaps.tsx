"use client";

import { day } from "@atlas/ops-ui";
import { DataTable, ErrorBox, FormDrawer, Icon, LOCAL_PAGING, NameCell, RowActions } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Collapse, Drawer, Form, Input, Select, Tag } from "antd";
import { useState } from "react";

import { CATALOG, gateway, useAct, useCan, useCatalog } from "@/lib/api";
import type { ParamCatalog, ParamStyle } from "@/lib/types";

export function ParamMaps({ onClose }: { onClose: () => void }) {
  const can = useCan();
  const act = useAct(CATALOG);
  const { modal } = App.useApp();
  const q = useCatalog();
  const styles = q.data?.styles ?? [];
  const [editing, setEditing] = useState<{ style?: ParamStyle } | null>(null);

  const remove = (s: ParamStyle) =>
    modal.confirm({
      title: `删除参数映射「${s.name}」？`,
      content: "删除后不可恢复。正在被模型使用或被其他映射继承时，无法删除。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: () => act(() => gateway.del(`/param-styles/${s.code}`), "已删除"),
    });

  return (
    <Drawer
      open
      width={820}
      title="参数映射"
      onClose={onClose}
      extra={
        <Button icon={<Icon name="plus" size={14} />} disabled={!can.write || !q.data} title={can.writeHint} onClick={() => setEditing({})}>
          新建映射
        </Button>
      }
    >
      <DataTable<ParamStyle>
        inset
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={styles}
        pagination={LOCAL_PAGING}
        empty="暂无参数映射"
        onOpen={(style) => setEditing({ style })}
        columns={[
          { title: "映射", minWidth: 200, render: (_, s) => <NameCell name={s.name} sub={s.code} mono tags={s.builtin && <Tag>内置</Tag>} /> },
          { title: "继承自", width: 140, render: (_, s) => (s.base ? (styles.find((x) => x.code === s.base)?.name ?? s.base) : "—") },
          { title: "描述", minWidth: 200, render: (_, s) => s.description || "—" },
          { title: "更新日期", width: 120, render: (_, s) => (s.updated_at ? day(s.updated_at) : "—") },
          {
            title: "操作",
            width: 110,
            render: (_, s) => (
              <RowActions
                items={[
                  { key: "edit", label: can.write ? "编辑" : "查看", primary: true, onClick: () => setEditing({ style: s }) },
                  !s.builtin && { key: "remove", label: "删除", danger: true, disabled: !can.owner, hint: can.ownerHint, onClick: () => remove(s) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && q.data && <MapForm catalog={q.data} style={editing.style} onClose={() => setEditing(null)} />}
    </Drawer>
  );
}

interface FormValues {
  code: string;
  name: string;
  description?: string;
  base?: string | null;
  templates: string;
}

const EXAMPLE = `{
  "openai": {
    "thinking": {
      "adaptive": {"enable_thinking": true},
      "off": {"enable_thinking": false}
    }
  }
}`;

function parseTemplates(text: string): ParamStyle["templates"] | null {
  if (!text.trim()) return {};
  try {
    return JSON.parse(text) as ParamStyle["templates"];
  } catch {
    return null;
  }
}

function MapForm({ catalog, style: s, onClose }: { catalog: ParamCatalog; style?: ParamStyle; onClose: () => void }) {
  const can = useCan();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<FormValues>();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const baseCode = Form.useWatch("base", form);
  const base = catalog.styles.find((x) => x.code === baseCode);

  async function submit(v: FormValues) {
    setBusy(true);
    setError(null);
    const body = { name: v.name.trim(), description: v.description ?? "", base: v.base || null, templates: parseTemplates(v.templates) ?? {} };
    try {
      if (s) await gateway.put(`/param-styles/${s.code}`, body);
      else await gateway.post("/param-styles", { ...body, code: v.code.trim() });
      await qc.invalidateQueries({ queryKey: CATALOG });
      message.success("已保存，对使用该映射的模型立即生效");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={s ? "编辑映射" : "新建映射"}
      width={720}
      busy={busy}
      disabled={!can.write}
      hint={can.writeHint}
      onClose={onClose}
      onSubmit={() => form.submit()}
    >
      <ErrorBox error={error} />
      <Form<FormValues>
        form={form}
        layout="vertical"
        disabled={!can.write}
        onFinish={(v) => void submit(v)}
        initialValues={{
          code: s?.code,
          name: s?.name,
          description: s?.description,
          base: s ? s.base : "standard",
          templates: s ? JSON.stringify(s.templates, null, 2) : EXAMPLE,
        }}
      >
        <div className="ops-cols-2">
          <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请输入名称" }]}>
            <Input maxLength={100} placeholder="例如：Kimi" />
          </Form.Item>
          <Form.Item
            name="code"
            label="编码"
            tooltip="创建后不可修改"
            rules={[{ required: !s, pattern: /^[a-z][a-z0-9_-]{0,63}$/, message: "应为小写字母、数字、- 或 _，以字母开头" }]}
          >
            <Input disabled={!can.write || !!s} className="ops-mono" placeholder="例如：kimi" />
          </Form.Item>
        </div>
        <Form.Item name="base" label="继承自" tooltip="未定义的参数使用所继承映射的配置">
          <Select allowClear placeholder="不继承" options={catalog.styles.filter((x) => x.code !== s?.code).map((x) => ({ value: x.code, label: x.name }))} />
        </Form.Item>
        <Form.Item name="description" label="描述">
          <Input maxLength={2000} />
        </Form.Item>
        <Form.Item
          name="templates"
          label="映射规则（JSON）"
          tooltip={'结构为 {接口格式: {通用参数: {取值: 上游请求片段}}}。取值为 "*" 时匹配任意值，片段中的 "{value}" 替换为参数值'}
          rules={[{ validator: async (_, v: string) => (parseTemplates(v ?? "") ? undefined : Promise.reject(new Error("JSON 格式不正确"))) }]}
        >
          <Input.TextArea rows={14} className="ops-mono" spellCheck={false} />
        </Form.Item>
      </Form>
      <Collapse
        ghost
        items={[
          {
            key: "generic",
            label: "通用参数列表",
            children: (
              <DataTable
                inset
                rowKey="key"
                dataSource={catalog.generic}
                pagination={LOCAL_PAGING}
                columns={[
                  { title: "参数", minWidth: 180, render: (_, g) => <NameCell name={g.label} sub={g.key} mono /> },
                  { title: "描述", minWidth: 220, dataIndex: "description" },
                  { title: "取值", width: 180, render: (_, g) => (g.placeholder_only ? `仅用于占位符 {${g.key}}` : g.choices?.length ? g.choices.join("、") : "数值") },
                ]}
              />
            ),
          },
          ...(base
            ? [{ key: "base", label: `「${base.name}」的映射规则`, children: <pre className="ops-code">{JSON.stringify(base.templates, null, 2)}</pre> }]
            : []),
        ]}
      />
    </FormDrawer>
  );
}
