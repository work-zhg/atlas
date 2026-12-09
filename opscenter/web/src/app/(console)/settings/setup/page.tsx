"use client";

/**
 * 新租户初始化（c4-model/opscenter/design-tenant-setup.html）：各系统给新企业准备什么，一页看全；
 * Atlas 通用助手的配置在这里改。
 *
 * ★ 初始化项由各系统定义，这里只读：开通租户、注册方案里逐项勾选；模型、技能的「开通时默认」
 *   在各自的市场里按模型 / 技能标。
 * ★ 通用助手的配置全平台一份（Atlas 的系统参数 setup.general_agent）：改了只影响以后建的；
 *   已经建好的是企业自己的，不跟着变。企业引导里的「一键创建通用助手」也用这一份。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Form, Input, Select, Space, Switch, Table, Tag, Tooltip } from "antd";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ErrorBox, OBSERVER_TIP, PageHead, SystemIcon, errorText } from "@/components/common";
import { type SetupItem, useSetupItems } from "@/components/setup";
import { sys } from "@/lib/api";
import { useAccess } from "@/lib/session";

/** 有这个初始化项的系统维护通用助手的配置 */
const GENERAL_AGENT = "general_agent";

/** 各项的配置在哪改 */
const WHERE: Record<string, { label: string; href: string }> = {
  default_models: { label: "模型市场里标「开通时默认添加」", href: "/settings/models" },
  default_skills: { label: "技能市场里标「开通时默认安装」", href: "/settings/skills" },
};

export default function SetupPage() {
  const q = useSetupItems();
  const atlas = q.data?.items.find((i) => i.code === GENERAL_AGENT)?.system;
  return (
    <>
      <PageHead title="新租户初始化" sub="新企业开通时各系统给它准备好的东西。开通租户、注册方案里逐项勾选做不做；做不了的（比如没有可用的模型）跳过，不卡住开通" />
      <ErrorBox error={q.error} />
      {!!q.data?.unavailable.length && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`暂时问不到 ${q.data.unavailable.join("、")} 的初始化项`} />
      )}
      <Card title="初始化项" style={{ marginBottom: 16 }}>
        <Table<SetupItem>
          rowKey={(i) => `${i.system}:${i.code}`}
          pagination={false}
          loading={q.isLoading}
          dataSource={q.data?.items ?? []}
          locale={{ emptyText: "各系统都没有初始化项" }}
          columns={[
            {
              title: "系统",
              width: 160,
              render: (_, i) => (
                <div className="ops-row" style={{ gap: 6 }}>
                  <SystemIcon code={i.system} size={20} />
                  {i.system_name}
                </div>
              ),
            },
            {
              title: "初始化项",
              render: (_, i) => (
                <div>
                  <b>{i.name}</b> <span className="ops-sub ops-mono">{i.code}</span>
                  {i.description && <div className="ops-sub">{i.description}</div>}
                </div>
              ),
            },
            { title: "默认", width: 90, render: (_, i) => (i.default_on ? <Tag color="success">开</Tag> : <Tag>关</Tag>) },
            {
              title: "内容在哪改",
              width: 260,
              render: (_, i) => {
                const where = WHERE[i.code];
                return where ? (
                  <Link href={where.href}>{where.label}</Link>
                ) : i.code === GENERAL_AGENT ? (
                  <span>下面的「通用助手」</span>
                ) : (
                  <span className="ops-muted">—</span>
                );
              },
            },
          ]}
        />
      </Card>
      {atlas && <GeneralAgentCard system={atlas} />}
    </>
  );
}

interface Template {
  name: string;
  description: string;
  avatar_key: string;
  system_prompt: string;
  tool_names: string[];
  knowledge_all_readable: boolean;
  approval_mode: "plan" | "manual" | "auto";
  model_preference: string[];
}

interface TemplateOut {
  template: Template;
  customized: boolean;
  builtin: Template;
}

const TOOLS = [
  { value: "write_todos", label: "计划（待办清单）" },
  { value: "ask_user_question", label: "向用户提问" },
  { value: "filesystem", label: "文件" },
  { value: "bash", label: "Shell" },
  { value: "memory", label: "记忆" },
  { value: "chart", label: "图表" },
  { value: "task", label: "子智能体" },
];

const APPROVAL = [
  { value: "auto", label: "自动（危险操作才问）" },
  { value: "manual", label: "手动（每步都问）" },
  { value: "plan", label: "先规划" },
];

function GeneralAgentCard({ system }: { system: string }) {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(system));
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<Template>();
  const key = ["general-agent-template", system];
  const q = useQuery({ queryKey: key, queryFn: () => sys(system).get<TemplateOut>("/tenant-setup/general-agent") });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (q.data) form.setFieldsValue(q.data.template);
  }, [q.data, form]);

  async function save(template: Template | null) {
    setBusy(true);
    setError(null);
    try {
      const out = await sys(system).put<TemplateOut>("/tenant-setup/general-agent", { template });
      qc.setQueryData(key, out);
      form.setFieldsValue(out.template);
      message.success(template ? "已保存：只影响以后建的通用助手" : "已恢复内置配置");
    } catch (e) {
      setError(e);
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={
        <div className="ops-row" style={{ gap: 6 }}>
          <SystemIcon code={system} size={20} />
          通用助手 {q.data && (q.data.customized ? <Tag color="processing">改过</Tag> : <Tag>内置配置</Tag>)}
        </div>
      }
      extra={<span className="ops-sub">全平台一份；企业引导里的「一键创建通用助手」也用这份</span>}
    >
      <ErrorBox error={q.error ?? error} />
      <Form<Template> form={form} layout="vertical" requiredMark={false} disabled={!admin} onFinish={(v) => void save({ ...q.data!.template, ...v })}>
        <div className="ops-cols-2">
          <Form.Item name="name" label="名称" rules={[{ required: true, message: "请输入名称" }]}>
            <Input maxLength={128} />
          </Form.Item>
          <Form.Item name="description" label="说明">
            <Input maxLength={2048} />
          </Form.Item>
        </div>
        <Form.Item name="system_prompt" label="系统提示词">
          <Input.TextArea autoSize={{ minRows: 5, maxRows: 16 }} />
        </Form.Item>
        <Form.Item name="tool_names" label="工具">
          <Checkbox.Group options={TOOLS} />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="knowledge_all_readable" label="知识库" valuePropName="checked" extra="开 = 能查使用者有权限的全部知识库">
            <Switch checkedChildren="使用者能读的全部" unCheckedChildren="不查" />
          </Form.Item>
          <Form.Item name="approval_mode" label="审批模式">
            <Select options={APPROVAL} />
          </Form.Item>
        </div>
        <Form.Item
          name="model_preference"
          label="模型偏好"
          extra="按顺序取企业里第一个可用的全员可选对话模型；偏好的都没有，取任意一个全员可选的；一个都没有就跳过。不核对存在：各企业的模型不一样"
        >
          <Select mode="tags" placeholder="如 qwen4-35b-a3b" tokenSeparators={[",", " "]} />
        </Form.Item>
        <Space>
          <Tooltip title={admin ? undefined : OBSERVER_TIP}>
            <Button type="primary" htmlType="submit" loading={busy} disabled={!admin || !q.data}>
              保存
            </Button>
          </Tooltip>
          {q.data?.customized && (
            <Button disabled={!admin || busy} onClick={() => void save(null)}>
              恢复内置配置
            </Button>
          )}
        </Space>
      </Form>
    </Card>
  );
}
