/**
 * 工具调用 → 给人看的「步骤」：阅读 report.md、运行命令 pnpm test、查看记忆：工作。
 *
 * ★ 平台自己的工具怎么说由后端给（StepVocab，GET /v1/tools/steps，engine 工具注册表里的唯一一份），
 *   这里不再写一份。MCP 工具按 tool.started 里的来源显示「调用 服务 · 工具」；其余（CLI 子智能体
 *   的工具名本来就是 CLI 给的标题，如「Write hello.py」）原样显示，不去猜它们是什么动作。
 */
import type { ToolStepsResponse } from "@atlas/api-types/agent";
import { type IconName } from "@atlas/ui";
import type { ToolCall } from "./run-reducer";

export interface StepView {
  icon: IconName;
  /** 动作：阅读、运行命令…… */
  label: string;
  /** 动作的对象：文件、命令、关键词 */
  target: string;
}

/** 模型侧工具名 → 图标、动作、从参数里取对象的字段（按顺序取第一个有值的） */
export type StepVocab = ToolStepsResponse["steps"];

/** CLI 里平台工具的名字（bridge 本机 MCP 上的服务 atlas）：去掉前缀后和原生同名 */
const PLATFORM_PREFIX = "mcp__atlas__";

function pick(args: unknown, fields: string[]): string {
  if (!args || typeof args !== "object") return "";
  const obj = args as Record<string, unknown>;
  for (const f of fields) {
    const v = obj[f];
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  return "";
}

/** 一行放得下的对象：多行命令只取第一行 */
function oneLine(s: string, max = 80): string {
  const first = s.split("\n")[0] ?? "";
  return first.length > max ? `${first.slice(0, max)}…` : first;
}

function knownOf(name: string, vocab: StepVocab) {
  return vocab[name.startsWith(PLATFORM_PREFIX) ? name.slice(PLATFORM_PREFIX.length) : name];
}

export function stepView(call: ToolCall, vocab: StepVocab): StepView {
  const known = knownOf(call.name, vocab);
  if (known) {
    const fields = known.target;
    return {
      // 后端给的是图标名：两端的图标集同步维护，对不上时页面上就是空白图标，不影响内容
      icon: known.icon as IconName,
      label: known.label,
      target: oneLine(pick(call.args, fields) || (fields.length ? call.argsPreview ?? "" : "")),
    };
  }
  if (call.mcp) {
    return { icon: "plug", label: `调用 ${call.mcp.server} · ${call.mcp.tool}`, target: oneLine(call.argsPreview ?? "") };
  }
  // CLI 的工具：名字就是它给的标题
  return { icon: "wrench", label: call.name, target: oneLine(call.argsPreview ?? "") };
}

/** 工具名给人看的叫法（审批卡片里用）：平台自己的工具说动作，其余原样 */
export function toolLabel(name: string, vocab: StepVocab): string {
  return knownOf(name, vocab)?.label ?? name;
}

/**
 * 一组步骤的标题：进行中说正在做什么，结束了说做了几步。
 * live = 这一轮还在跑；历史轮次里仍标着 running 的是没等到结果就结束了的，不说「正在」。
 */
export function stepsTitle(calls: ToolCall[], vocab: StepVocab, live = true): string {
  const running = live ? [...calls].reverse().find((c) => c.status === "running") : undefined;
  if (running) {
    const v = stepView(running, vocab);
    return `正在${v.label}${v.target ? ` ${v.target}` : ""}…`;
  }
  const failed = calls.filter((c) => c.status === "error").length;
  return failed
    ? `已完成 ${calls.length} 个步骤，${failed} 个没成功`
    : `已完成 ${calls.length} 个步骤`;
}

export function stepDuration(ms: number | undefined): string {
  if (ms === undefined) return "";
  return ms < 1000 ? `${Math.max(ms, 1)}ms` : `${(ms / 1000).toFixed(1)}s`;
}
