"use client";

import { NO_WRITE } from "@atlas/ops-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Collapse, Form, Input, Select, Skeleton, Switch } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { agent, type GeneralAgentTemplate, KEY, SAVED, useCan, useGeneralAgent, useMcp, useSkills } from "./api";

const APPROVAL = [
  { value: "auto", label: t("approval.auto") },
  { value: "manual", label: t("approval.manual") },
  { value: "plan", label: t("approval.plan") },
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
      message.success(template ? SAVED : t("agent.restored"));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <FormDrawer
      title={t("template.agents")}
      width={680}
      busy={busy}
      disabled={!can.write || !q.data}
      hint={can.write ? undefined : NO_WRITE}
      onClose={onClose}
      onSubmit={() => form.submit()}
      extra={
        q.data?.customized && (
          <Button disabled={!can.write || busy} onClick={() => void save(null)}>
            {t("agent.restore")}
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
          <Form.Item name="name" label={t("common.name")} rules={[{ required: true, whitespace: true, message: t("common.enterName") }]}>
            <Input maxLength={128} />
          </Form.Item>
          <Form.Item name="description" label={t("common.description")}>
            <Input maxLength={2048} />
          </Form.Item>
          <Form.Item name="system_prompt" label={t("agent.prompt")}>
            <Input.TextArea autoSize={{ minRows: 5, maxRows: 16 }} />
          </Form.Item>
          <Form.Item name="tool_names" label={t("agent.tools")}>
            <Checkbox.Group options={q.data.tools.map((t) => ({ value: t.name, label: t.display_name, title: t.description }))} />
          </Form.Item>
          <Form.Item name="skills" label={t("common.skill")} tooltip={t("agent.skillsHint")}>
            <Select mode="multiple" placeholder={t("agent.chooseSkills")} options={installed.map((slug) => ({ value: slug, label: slug }))} />
          </Form.Item>
          <Form.Item name="mcp_tools" label={t("agent.mcpTools")} tooltip={t("agent.mcpHint")}>
            <Select mode="tags" placeholder={t("agent.chooseTools")} options={mcpTools} tokenSeparators={[",", " "]} />
          </Form.Item>
          <Form.Item name="suggested_questions" label={t("agent.suggestions")}>
            <Select mode="tags" open={false} suffixIcon={null} placeholder={t("signup.enterToAdd")} />
          </Form.Item>
          <Collapse
            ghost
            items={[
              {
                key: "more",
                label: t("common.advancedSettings"),
                forceRender: true,
                children: (
                  <>
                    <Form.Item name="approval_mode" label={t("agent.approval")}>
                      <Select options={APPROVAL} />
                    </Form.Item>
                    <div className="ops-cols-2">
                      <Form.Item name="browser" label={t("agent.browser")} valuePropName="checked" tooltip={t("agent.browserNote")}>
                        <Switch />
                      </Form.Item>
                      <Form.Item name="knowledge_all_readable" label={t("agent.knowledgeNote")} valuePropName="checked">
                        <Switch />
                      </Form.Item>
                    </div>
                    <Form.Item name="model_preference" label={t("agent.models")} tooltip={t("agent.modelsNote")}>
                      <Select mode="tags" placeholder={t("agent.enterModel")} tokenSeparators={[",", " "]} />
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
