"use client";

import { NO_WRITE } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Collapse, Form, Input, Select, Skeleton, Switch } from "antd";
import { useState } from "react";

import { agent, type GeneralAgentTemplate, KEY, SAVED, useCan, useGeneralAgent, useMcp, useSkills } from "./api";

const APPROVAL = [
  { value: "auto", label: "自动（仅高风险操作需确认）" },
  { value: "manual", label: "手动（每次操作需确认）" },
  { value: "plan", label: "先规划后执行" },
];

export function AgentDrawer({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const can = useCan("atlas");
  const [form] = Form.useForm<GeneralAgentTemplate>();
  const q = useGeneralAgent();
  const installed = (useSkills().data?.skills ?? []).map((s) => s.split("@")[0]);
  const mcpTools = (useMcp().data?.services ?? []).flatMap((s) =>
    s.tools.map((t) => ({ value: `mcp:${s.name}:${t.name}`, label: `${s.display_name || s.name} · ${t.name}` })),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function save(template: GeneralAgentTemplate | null) {
    setBusy(true);
    try {
      qc.setQueryData(KEY.agent, await agent.put("/tenant-setup/general-agent", { template }));
      message.success(template ? SAVED : "已恢复默认配置");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title="默认智能体"
      width={680}
      busy={busy}
      disabled={!can.write || !q.data}
      hint={can.write ? undefined : NO_WRITE}
      onClose={onClose}
      onSubmit={() => form.submit()}
      extra={
        q.data?.customized && (
          <Button disabled={!can.write || busy} onClick={() => void save(null)}>
            恢复默认配置
          </Button>
        )
      }
    >
      <ErrorBox error={q.error ?? error} />
      {!q.data ? (
        <Skeleton active />
      ) : (
        <Form<GeneralAgentTemplate>
          form={form}
          layout="vertical"
          disabled={!can.write}
          initialValues={q.data.template}
          onFinish={(v) => void save({ ...q.data.template, ...v })}
        >
          <Form.Item name="name" label="名称" rules={[{ required: true, whitespace: true, message: "请输入名称" }]}>
            <Input maxLength={128} />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input maxLength={2048} />
          </Form.Item>
          <Form.Item name="system_prompt" label="系统提示词">
            <Input.TextArea autoSize={{ minRows: 5, maxRows: 16 }} />
          </Form.Item>
          <Form.Item name="tool_names" label="工具">
            <Checkbox.Group options={q.data.tools.map((t) => ({ value: t.name, label: t.display_name, title: t.description }))} />
          </Form.Item>
          <Form.Item name="skills" label="技能" tooltip="从默认技能中选择">
            <Select mode="multiple" placeholder="选择技能" options={installed.map((slug) => ({ value: slug, label: slug }))} />
          </Form.Item>
          <Form.Item name="mcp_tools" label="MCP 工具" tooltip="从公开的默认 MCP 服务中选择">
            <Select mode="tags" placeholder="选择工具" options={mcpTools} tokenSeparators={[",", " "]} />
          </Form.Item>
          <Form.Item name="suggested_questions" label="推荐问题">
            <Select mode="tags" open={false} suffixIcon={null} placeholder="输入后按回车添加" />
          </Form.Item>
          <Collapse
            ghost
            items={[
              {
                key: "more",
                label: "高级设置",
                forceRender: true,
                children: (
                  <>
                    <Form.Item name="approval_mode" label="审批模式">
                      <Select options={APPROVAL} />
                    </Form.Item>
                    <div className="ops-cols-2">
                      <Form.Item name="browser" label="浏览器" valuePropName="checked" tooltip="需同时启用 Shell 工具">
                        <Switch />
                      </Form.Item>
                      <Form.Item name="knowledge_all_readable" label="检索用户可访问的全部知识库" valuePropName="checked">
                        <Switch />
                      </Form.Item>
                    </div>
                    <Form.Item name="model_preference" label="首选模型" tooltip="按顺序使用第一个可用的模型；均不可用时，使用企业内任一可用模型">
                      <Select mode="tags" placeholder="输入模型 ID" tokenSeparators={[",", " "]} />
                    </Form.Item>
                  </>
                ),
              },
            ]}
          />
        </Form>
      )}
    </FormDrawer>
  );
}
