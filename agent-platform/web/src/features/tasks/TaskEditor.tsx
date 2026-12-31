"use client";

import { ErrorBox, errorText, Icon, useLeaveGuard } from "@atlas/ui";
import { selectableModels, useAgentModels } from "@atlas/chat-ui/src/api/models";
import { APPROVAL_MODES } from "@atlas/chat-ui/src/lib/labels";
import { Alert, App, Button, Form, Input, Select, Skeleton, Tag, Tooltip } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";

import { useAgent, useAgents, useDefaultAgent } from "@/api/agents";
import { useDeviceChoices } from "@/api/devices";
import { useChannels } from "@/api/notifications";
import { type ScheduledTask, useSaveTask, useTryTask } from "@/api/scheduled-tasks";
import { Choice, Group } from "@/features/editor/parts";
import studio from "@/features/editor/studio.module.css";
import { t } from "@/i18n";

import { type AgentAbility, abilityOf, bodyOf, type TaskForm } from "./form";
import { NoticeFields } from "./NoticeFields";
import { ruleText } from "./rule";
import { RuleEditor } from "./RuleEditor";
import styles from "./tasks.module.css";
import { TrialPanel } from "./TrialPanel";

type Section = "what" | "when" | "how" | "notice";

interface Props {
  start: TaskForm;
  task?: ScheduledTask;
  draftId?: string;
  actsForMe?: boolean;
  headExtra?: ReactNode;
}

function DeviceField({ cliType, value, task, onChange }: { cliType: string; value: string | null; task?: ScheduledTask; onChange: (id: string) => void }) {
  const choicesQ = useDeviceChoices(cliType);
  const choices = choicesQ.data ?? [];
  const chosen = choices.find((c) => c.id === (value ?? choices.find((one) => one.is_default)?.id));
  const gone = value && choicesQ.isSuccess && !chosen;
  const options = choices.map((c) => ({ value: c.id, label: c.online ? c.name : t("task.offlineDevice", { name: c.name }) }));
  return (
    <Form.Item
      label={t("task.device")}
      required
      validateStatus={gone ? "error" : undefined}
      help={gone ? t("fireReason.deviceGone") : choicesQ.isError ? errorText(choicesQ.error) : undefined}
    >
      <Select
        value={gone ? (task?.device?.name ?? undefined) : chosen?.id}
        loading={choicesQ.isPending}
        placeholder={t("task.chooseDevice")}
        notFoundContent={t("task.noDevice")}
        options={options}
        onChange={onChange}
      />
      {chosen && !chosen.online && <Alert type="info" showIcon style={{ marginTop: 8 }} message={t("task.offlineNote", { name: chosen.name })} />}
      {chosen?.online && !chosen.has_cli && <Alert type="warning" showIcon style={{ marginTop: 8 }} message={t("picker.cliMissing", { cli: cliType })} />}
    </Form.Item>
  );
}

function ModelField({ agentId, ability, value, onChange }: { agentId: string; ability: AgentAbility; value: string | null; onChange: (model: string | null) => void }) {
  const modelsQ = useAgentModels(agentId);
  const nameOf = (code: string) => modelsQ.data?.data.find((m) => m.model === code)?.display_name || code;
  return (
    <Form.Item label={t("common.model")}>
      <Select
        value={value ?? ""}
        loading={modelsQ.isPending}
        options={[
          { value: "", label: t("task.agentModel", { model: nameOf(ability.model) }) },
          ...selectableModels(modelsQ.data).map((m) => ({ value: m.model, label: m.display_name || m.model })),
        ]}
        onChange={(model) => onChange(model || null)}
      />
    </Form.Item>
  );
}

function Interactions({ ability }: { ability: AgentAbility }) {
  const shown = [
    { label: t("task.canNotify"), hint: t("task.canNotifyHint") },
    ability.asks && { label: t("task.canAsk"), hint: t("task.canAskHint") },
    ability.takeover && { label: t("task.canTakeover"), hint: t("task.canTakeoverHint") },
  ].filter((one) => one !== false);
  return (
    <div className={styles.interactions}>
      <span className={styles.faint}>{t("task.interactions")}</span>
      {shown.map(({ label, hint }) => (
        <Tooltip key={label} title={hint}>
          <Tag style={{ marginInlineEnd: 0 }}>{label}</Tag>
        </Tooltip>
      ))}
    </div>
  );
}

function ModeFields({ ability, value, onChange }: { ability: AgentAbility; value: TaskForm["mode"]; onChange: (mode: TaskForm["mode"]) => void }) {
  const current = value ?? ability.defaultMode;
  return (
    <div className={studio.choices} role="radiogroup" aria-label={t("task.mode")}>
      {APPROVAL_MODES.filter((m) => ability.modes.includes(m.value)).map((m) => (
        <Choice
          key={m.value}
          checked={current === m.value}
          title={m.value === ability.defaultMode ? t("task.defaultMode", { mode: m.label }) : m.label}
          desc={m.hint}
          onClick={() => onChange(m.value === ability.defaultMode ? null : m.value)}
        />
      ))}
    </div>
  );
}

export function TaskEditor({ start, task, draftId, actsForMe = false, headExtra }: Props) {
  const router = useRouter();
  const { message } = App.useApp();
  const [form, setForm] = useState(start);
  const [checked, setChecked] = useState(false);
  const [open, setOpen] = useState<Record<Section, boolean>>({ what: true, when: true, how: true, notice: true });
  const patch = (part: Partial<TaskForm>) => setForm((now) => ({ ...now, ...part }));

  const agentsQ = useAgents({ status: "enabled" });
  const defaultQ = useDefaultAgent();
  const agents = agentsQ.data?.data ?? [];
  const agentId = form.agentId ?? defaultQ.data?.id ?? agents[0]?.id;
  const agentQ = useAgent(agentId);
  const ability = agentQ.data && abilityOf(agentQ.data);
  const known = useChannels();
  const channels = form.channels ?? known.defaults;

  const save = useSaveTask(task?.id);
  const trial = useTryTask();
  const dirty = form !== start && !save.isSuccess;
  useLeaveGuard(dirty);

  const back = task ? `/tasks/${task.id}` : "/tasks";
  const lacking = { name: !form.name.trim(), instructions: !form.instructions.trim() };

  const ready = () => {
    setChecked(true);
    if (!agentId || !ability || lacking.name || lacking.instructions) {
      setOpen((now) => ({ ...now, what: true }));
      return null;
    }
    return bodyOf(form, agentId, channels, ability);
  };
  const submit = () => {
    const body = ready();
    if (!body) return;
    save.mutate(task ? body : { ...body, id: draftId, enabled: true }, {
      onSuccess: (saved) => {
        message.success(task ? t("common.saved") : t("task.created"));
        router.push(`/tasks/${saved.id}`);
      },
      onError: (e) => message.error(errorText(e)),
    });
  };
  const tryOnce = () => {
    const body = ready();
    if (body) trial.mutate({ ...body, task_id: task?.id });
  };

  const failed = [agentsQ, defaultQ].find((q) => q.isLoadingError);
  if (failed) {
    return (
      <div className={studio.studio} style={{ padding: 32 }}>
        <ErrorBox error={failed.error} onRetry={() => void Promise.all([agentsQ.refetch(), defaultQ.refetch()])} />
      </div>
    );
  }
  if (agentsQ.isPending || defaultQ.isPending) {
    return (
      <div className={studio.studio} style={{ padding: 32 }}>
        <Skeleton active paragraph={{ rows: 10 }} />
      </div>
    );
  }

  const listed = agents.map((a) => ({ value: a.id, label: a.name }));
  const options = task && !agents.some((a) => a.id === task.agent.id) ? [...listed, { value: task.agent.id, label: task.agent.name }] : listed;
  const toggle = (key: Section) => () => setOpen((now) => ({ ...now, [key]: !now[key] }));
  const missing = (key: keyof typeof lacking, help: string) => (checked && lacking[key] ? { validateStatus: "error" as const, help } : {});
  const modeLabel = APPROVAL_MODES.find((m) => m.value === (form.mode ?? ability?.defaultMode))?.label;

  return (
    <div className={studio.studio}>
      <header className={studio.head}>
        <Link href={back} aria-label={t("common.back")}>
          <Button type="text" tabIndex={-1} icon={<Icon name="left" size={16} />} />
        </Link>
        <span className={studio.name}>{task ? t("task.editing", { name: task.name }) : t("task.create")}</span>
        {headExtra}
        <span style={{ flex: 1 }} />
        <Link href={back}>
          <Button tabIndex={-1}>{t("common.cancel")}</Button>
        </Link>
        <Button type="primary" loading={save.isPending} disabled={form.channels === null && !known.ready} onClick={submit}>
          {task ? t("common.save") : t("task.saveAndEnable")}
        </Button>
      </header>

      <div className={studio.body}>
        <div className={studio.left}>
          <div className={studio.leftIn}>
            <Group title={t("task.what")} summary={form.name} open={open.what} onToggle={toggle("what")}>
              <Form layout="vertical">
                <Form.Item label={t("common.name")} required {...missing("name", t("common.enterName"))}>
                  <Input value={form.name} maxLength={128} onChange={(e) => patch({ name: e.target.value })} />
                </Form.Item>
                <Form.Item label={t("common.agent")} required help={agentQ.isError ? errorText(agentQ.error) : undefined} validateStatus={agentQ.isError ? "error" : undefined}>
                  <Select
                    showSearch
                    optionFilterProp="label"
                    value={agentId}
                    options={options}
                    notFoundContent={t("home.noAgents")}
                    onChange={(id) => patch({ agentId: id, deviceId: null, model: null, mode: null })}
                  />
                </Form.Item>
                {ability?.onDevice && ability.cliType && (
                  <DeviceField cliType={ability.cliType} value={form.deviceId} task={task} onChange={(deviceId) => patch({ deviceId })} />
                )}
                {agentId && ability && !ability.isCli && (
                  <ModelField agentId={agentId} ability={ability} value={form.model} onChange={(model) => patch({ model })} />
                )}
                <Form.Item label={t("task.instructions")} required style={{ marginBottom: 10 }} {...missing("instructions", t("task.enterInstructions"))}>
                  <Input.TextArea
                    value={form.instructions}
                    autoSize={{ minRows: 6, maxRows: 20 }}
                    maxLength={20_000}
                    placeholder={t("task.instructionsExample")}
                    onChange={(e) => patch({ instructions: e.target.value })}
                  />
                </Form.Item>
              </Form>
              {ability && <Interactions ability={ability} />}
              {actsForMe && <Alert type="warning" showIcon style={{ marginTop: 12 }} message={t("task.actsForMe")} />}
            </Group>

            <Group title={t("task.when")} summary={ruleText(form.time)} open={open.when} onToggle={toggle("when")}>
              <RuleEditor value={form.time} timezone={form.timezone} onChange={(time) => patch({ time })} />
            </Group>

            <Group title={t("task.how")} summary={modeLabel} open={open.how} onToggle={toggle("how")}>
              {ability && ability.modes.length > 0 && <ModeFields ability={ability} value={form.mode} onChange={(mode) => patch({ mode })} />}
              <dl className={styles.facts}>
                <dt>{t("task.eachRun")}</dt>
                <dd>{t("task.newChatEachRun")}</dd>
                <dt>{t("task.folder")}</dt>
                <dd>{task ? t("task.folderShared", { dir: task.workspace_dir }) : t("task.folderNew")}</dd>
                <dt>{t("task.stillRunning")}</dt>
                <dd>{t("task.skipThis")}</dd>
              </dl>
            </Group>

            <Group
              title={t("task.notice")}
              summary={[t("task.inApp"), ...channels.map(known.nameOf)].join(t("common.listSeparator"))}
              open={open.notice}
              onToggle={toggle("notice")}
            >
              <NoticeFields form={form} channels={channels} onChange={patch} />
            </Group>
          </div>
        </div>
        <TrialPanel threadId={trial.data?.thread_id} error={trial.error} busy={trial.isPending} actsForMe={actsForMe} onTry={tryOnce} />
      </div>
    </div>
  );
}
