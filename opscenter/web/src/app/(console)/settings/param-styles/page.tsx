"use client";

/**
 * 参数写法（模型平台 gw_param_style，shared/params.py 的 ParamStyle）：通用参数（思考、力度、温度……）的
 * 每个取值，写成上游请求里的哪段 JSON。平台级，企业登记模型、市场模型的线路都从这里选。
 *
 *   内置     产品自带的「标准」「通义千问」：能改不能删
 *   新建     来了一家写法不一样的厂商：在已有写法的基础上，只写不一样的那几个参数，不用发版
 *   删除     还有线路、市场模型用着的，或者别的写法以它为基础的，删不掉
 *
 * 模板：{格式: {通用参数: {取值或 "*": JSON 片段}}}。片段里整个字符串是 {value} 的换成这个参数的值，
 * 是 {thinking_budget} 这类的换成那个参数的值。格式是 anthropic / openai / google。
 */
import { DataTable, errorText, Icon, PageHead, RowActions } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Empty, Form, Input, Modal, Select, Space, Tag, Tooltip } from "antd";
import { useState } from "react";

import { ErrorBox, OBSERVER_TIP, OWNER_TIP } from "@/components/common";
import { modelOps } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAccess, useSystems, withCapability } from "@/lib/session";
import type { ParamCatalog, ParamStyle } from "@/lib/types";

export default function ParamStylesPage() {
  const { data: systems } = useSystems();
  const system = withCapability(systems, "model_market")[0];
  if (systems && !system)
    return (
      <>
        <PageHead title="参数写法" />
        <Empty description="没有登记模型平台" />
      </>
    );
  return system ? <Styles code={system.code} /> : null;
}

/** 模板里出现的「格式 · 参数」，列表里一眼看出这个写法改了什么 */
function coverage(style: ParamStyle): string[] {
  return Object.entries(style.templates ?? {}).flatMap(([fmt, keys]) => Object.keys(keys ?? {}).map((k) => `${fmt} · ${k}`));
}

function Styles({ code }: { code: string }) {
  const ops = modelOps(code);
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(code));
  const owner = acc.owner(acc.moduleOf(code));
  const key = ["param-catalog", code];
  const q = useQuery({ queryKey: key, queryFn: () => ops.get("/param-catalog") });
  const [editing, setEditing] = useState<{ style?: ParamStyle } | null>(null);
  const styles = q.data?.styles ?? [];

  const remove = (s: ParamStyle) =>
    modal.confirm({
      title: `删除写法「${s.name}」`,
      okText: "删除",
      okButtonProps: { danger: true },
      content: "还有线路、市场模型用着它，或者别的写法以它为基础的，删不掉。",
      onOk: async () => {
        try {
          await ops.del(`/param-styles/${s.code}`);
          message.success("已删除");
          await qc.invalidateQueries({ queryKey: key });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <>
      <PageHead
        title="参数写法"
        sub="通用参数（思考、力度、温度……）写成各家厂商的哪个字段。企业登记模型、市场模型的线路选它；改了全平台马上生效"
        extra={
          <Tooltip title={admin ? undefined : OBSERVER_TIP}>
            <Button type="primary" icon={<Icon name="plus" size={14} />} disabled={!admin} onClick={() => setEditing({})}>
              新建写法
            </Button>
          </Tooltip>
        }
      />
      <DataTable<ParamStyle>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="code"
        loading={q.isLoading}
        dataSource={styles}
        columns={[
          {
            title: "写法",
            render: (_, s) => (
              <div>
                <b>{s.name}</b> {s.builtin && <Tag>内置</Tag>}
                <div className="ops-sub ops-mono">{s.code}</div>
              </div>
            ),
          },
          {
            title: "基础写法",
            width: 120,
            render: (_, s) => (s.base ? (styles.find((x) => x.code === s.base)?.name ?? s.base) : "—"),
          },
          {
            title: "写了哪些参数",
            render: (_, s) => (
              <Space size={[4, 4]} wrap>
                {coverage(s).map((c) => (
                  <Tag key={c} className="ops-mono">
                    {c}
                  </Tag>
                ))}
              </Space>
            ),
          },
          { title: "说明", dataIndex: "description", ellipsis: true },
          { title: "修改时间", width: 150, render: (_, s) => (s.updated_at ? dateTime(s.updated_at) : "—") },
          {
            title: "",
            width: 100,
            align: "right",
            render: (_, s) => (
              <RowActions
                items={[
                  { key: "edit", label: "编辑", primary: true, disabled: !admin, hint: admin ? undefined : OBSERVER_TIP, onClick: () => setEditing({ style: s }) },
                  {
                    key: "remove",
                    label: "删除",
                    danger: true,
                    disabled: s.builtin || !owner,
                    hint: s.builtin ? "内置的不能删" : owner ? undefined : OWNER_TIP,
                    onClick: () => remove(s),
                  },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && q.data && (
        <StyleForm
          system={code}
          catalog={q.data}
          style={editing.style}
          onClose={() => setEditing(null)}
          onSaved={() => qc.invalidateQueries({ queryKey: key })}
        />
      )}
    </>
  );
}

interface FormValues {
  code: string;
  name: string;
  description: string;
  base: string | null;
  templates: string;
}

const TEMPLATE_HINT =
  '{格式: {通用参数: {取值或 "*": 要并进上游请求的 JSON 片段}}}；片段里 "{value}" 换成参数的值，"{thinking_budget}" 换成思考额度。只写和基础写法不一样的';

const EXAMPLE = `{
  "openai": {
    "thinking": {
      "adaptive": {"enable_thinking": true},
      "off": {"enable_thinking": false}
    }
  }
}`;

function StyleForm({
  system,
  catalog,
  style: s,
  onClose,
  onSaved,
}: {
  system: string;
  catalog: ParamCatalog;
  style?: ParamStyle;
  onClose: () => void;
  onSaved: () => Promise<unknown>;
}) {
  const ops = modelOps(system);
  const [form] = Form.useForm<FormValues>();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const base = Form.useWatch("base", form);
  const baseStyle = catalog.styles.find((x) => x.code === base);

  async function submit(v: FormValues) {
    let templates: ParamStyle["templates"];
    try {
      templates = v.templates.trim() ? (JSON.parse(v.templates) as ParamStyle["templates"]) : {};
    } catch (e) {
      setError(new Error(`模板不是合法的 JSON：${(e as Error).message}`));
      return;
    }
    setBusy(true);
    setError(null);
    const body = { name: v.name.trim(), description: v.description ?? "", base: v.base || null, templates };
    try {
      if (s) await ops.put(`/param-styles/${s.code}`, body);
      else await ops.post("/param-styles", { ...body, code: v.code.trim() });
      await onSaved();
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      width={820}
      title={s ? `编辑写法「${s.name}」` : "新建写法"}
      okText={s ? "保存" : "新建"}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
      maskClosable={false}
    >
      <ErrorBox error={error} />
      <Form<FormValues>
        form={form}
        layout="vertical"
        requiredMark={false}
        onFinish={submit}
        initialValues={{
          code: s?.code ?? "",
          name: s?.name ?? "",
          description: s?.description ?? "",
          base: s ? s.base : "standard",
          templates: s ? JSON.stringify(s.templates, null, 2) : EXAMPLE,
        }}
      >
        <div className="ops-cols-3">
          <Form.Item
            name="code"
            label="编码"
            rules={[{ required: !s, pattern: /^[a-z][a-z0-9_-]{0,63}$/, message: "小写字母、数字、- 和 _，以字母开头" }]}
            extra="线路按它引用；建好后不能改"
          >
            <Input disabled={!!s} className="ops-mono" placeholder="如 kimi" />
          </Form.Item>
          <Form.Item name="name" label="名字" rules={[{ required: true, whitespace: true, message: "请输入名字" }]}>
            <Input maxLength={100} placeholder="如 Kimi" />
          </Form.Item>
          <Form.Item name="base" label="基础写法" extra="没写的格式、参数用它的">
            <Select
              allowClear
              placeholder="从头写"
              options={catalog.styles.filter((x) => x.code !== s?.code).map((x) => ({ value: x.code, label: x.name }))}
            />
          </Form.Item>
        </div>
        <Form.Item name="description" label="说明">
          <Input.TextArea rows={2} maxLength={2000} placeholder="哪家厂商、和基础写法哪里不一样" />
        </Form.Item>
        <Form.Item
          name="templates"
          label="模板（JSON）"
          extra={TEMPLATE_HINT}
        >
          <Input.TextArea rows={14} className="ops-mono" spellCheck={false} />
        </Form.Item>
      </Form>
      <div className="ops-section">通用参数</div>
      <DataTable
        inset
        rowKey="key"
        dataSource={catalog.generic}
        columns={[
          { title: "参数", width: 150, render: (_, g) => <span className="ops-mono">{g.key}</span> },
          { title: "含义", render: (_, g) => `${g.label}：${g.description}` },
          {
            title: "取值",
            width: 240,
            render: (_, g) =>
              g.placeholder_only ? "只在片段里用 {" + g.key + "}" : g.choices?.length ? g.choices.join(" / ") : "数值，写 \"*\"",
          },
        ]}
      />
      {baseStyle && (
        <>
          <div className="ops-section">基础写法「{baseStyle.name}」的模板</div>
          <pre className="ops-mono" style={{ maxHeight: 220, overflow: "auto", fontSize: 12 }}>
            {JSON.stringify(baseStyle.templates, null, 2)}
          </pre>
        </>
      )}
    </Modal>
  );
}
