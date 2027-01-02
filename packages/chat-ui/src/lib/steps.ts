import type { ToolStepsResponse } from "@atlas/api-types/agent";
import { t } from "../i18n";
import type { ToolCall } from "./run-reducer";

export interface StepView {
  icon: string;
  label: string;
  target: string;
}

export type StepVocab = ToolStepsResponse["steps"];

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
      icon: known.icon,
      label: known.label,
      target: oneLine(pick(call.args, fields) || (fields.length ? call.argsPreview ?? "" : "")),
    };
  }
  if (call.mcp) {
    return { icon: "plug", label: t("step.callMcp", { server: call.mcp.server, tool: call.mcp.tool }), target: oneLine(call.argsPreview ?? "") };
  }
  return { icon: "wrench", label: call.name, target: oneLine(call.argsPreview ?? "") };
}

export function toolLabel(name: string, vocab: StepVocab): string {
  return knownOf(name, vocab)?.label ?? name;
}

export function isFailed(call: ToolCall): boolean {
  return call.status === "error" && call.outcome !== "not_run" && call.outcome !== "unknown";
}

export type StepsMark = "alert" | "ban" | "check" | "clock";

export function isDoing(call: ToolCall): boolean {
  return call.status === "running" && !call.held;
}

export function stepsMark(calls: ToolCall[]): StepsMark {
  if (calls.some((c) => c.held)) return "clock";
  if (calls.some((c) => (isFailed(c) || c.outcome === "unknown") && c.errorKind !== "auto_mode_denied")) return "alert";
  return calls.every((c) => c.outcome === "not_run") ? "ban" : "check";
}

export function stepsTitle(calls: ToolCall[], vocab: StepVocab, live = true): string {
  const running = live ? [...calls].reverse().find(isDoing) : undefined;
  if (running) {
    const v = stepView(running, vocab);
    return t("step.doing", { label: v.label, target: v.target ? ` ${v.target}` : "" });
  }
  if (live && calls.some((c) => c.held)) return t("step.awaitsConfirm");
  const failed = calls.filter(isFailed).length;
  const unknown = calls.filter((c) => c.outcome === "unknown").length;
  const tried = calls.filter((c) => c.outcome !== "not_run").length;
  const count = failed ? tried : tried - unknown;
  if (failed) return t("step.doneWithFailures", { count, failed });
  if (unknown) return t("step.doneWithUnknown", { count, unknown });
  return tried ? t("step.done", { count }) : t("step.allNotRun", { count: calls.length });
}

export function stepDuration(ms: number | undefined): string {
  if (ms === undefined) return "";
  return ms < 1000 ? `${Math.max(ms, 1)}ms` : `${(ms / 1000).toFixed(1)}s`;
}
