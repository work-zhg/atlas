import type { ScheduledTaskIn } from "@atlas/api-types/agent";
import type { ApprovalMode } from "@atlas/chat-ui/src/lib/events";

import type { AnyRule, ScheduledTask, TaskTemplate } from "@/api/scheduled-tasks";
import type { AgentDetail, AgentSpecIn } from "@/api/types";

import type { TaskPrefill } from "./handover";
import { WORKDAYS } from "./rule";

export interface TaskForm {
  name: string;
  agentId: string | undefined;
  deviceId: string | null;
  instructions: string;
  model: string | null;
  mode: ApprovalMode | null;
  time: AnyRule;
  timezone: string | undefined;
  channels: string[] | null;
  onFailed: boolean;
  everyRun: boolean;
}

const BLANK: TaskForm = {
  name: "",
  agentId: undefined,
  deviceId: null,
  instructions: "",
  model: null,
  mode: null,
  time: { kind: "calendar", at: ["09:00"], weekdays: WORKDAYS, day_of_month: null },
  timezone: undefined,
  channels: null,
  onFailed: true,
  everyRun: false,
};

export function fromTemplate(template: TaskTemplate | undefined): TaskForm {
  if (!template) return BLANK;
  const { task_name: name, instructions, time, notice } = template;
  return { ...BLANK, name, instructions, time, onFailed: notice.on_failed, everyRun: notice.every_run };
}

export function fromPrefill(given: TaskPrefill): TaskForm {
  return {
    ...BLANK,
    name: given.name ?? "",
    agentId: given.agent_id,
    deviceId: given.device_id ?? null,
    instructions: given.instructions ?? "",
    time: given.time ?? BLANK.time,
    timezone: given.timezone,
    everyRun: given.every_run ?? false,
  };
}

export function fromTask(task: ScheduledTask): TaskForm {
  return {
    name: task.name,
    agentId: task.agent.id,
    deviceId: task.device?.id ?? null,
    instructions: task.instructions,
    model: task.model,
    mode: task.approval_mode,
    time: task.time,
    timezone: task.timezone,
    channels: task.notice.channels,
    onFailed: task.notice.on_failed,
    everyRun: task.notice.every_run,
  };
}

export interface AgentAbility {
  cliType: string | undefined;
  onDevice: boolean;
  isCli: boolean;
  model: string;
  asks: boolean;
  takeover: boolean;
  modes: ApprovalMode[];
  defaultMode: ApprovalMode | undefined;
}

export function abilityOf(agent: AgentDetail): AgentAbility {
  const spec = agent.spec as unknown as AgentSpecIn;
  const isCli = spec.kind === "cli";
  return {
    isCli,
    cliType: isCli ? spec.cli?.cli_type : undefined,
    onDevice: isCli && spec.cli?.placement === "device",
    model: spec.model.model,
    asks: isCli || (spec.tool_names ?? []).includes("ask_user_question"),
    takeover: Boolean(spec.browser),
    modes: isCli ? [] : ((spec.approval?.allowed_modes ?? []) as ApprovalMode[]),
    defaultMode: isCli ? undefined : (spec.approval?.default_mode as ApprovalMode | undefined),
  };
}

export function bodyOf(form: TaskForm, agentId: string, channels: string[], ability: AgentAbility): ScheduledTaskIn {
  return {
    name: form.name.trim(),
    agent_id: agentId,
    device_id: ability.onDevice ? form.deviceId : null,
    instructions: form.instructions.trim(),
    model: ability.isCli ? null : form.model,
    approval_mode: ability.isCli ? null : form.mode,
    time: form.time,
    timezone: form.timezone,
    notice: { channels, on_failed: form.onFailed, every_run: form.everyRun },
  };
}
