import { useEffect, useState } from "react";

import { t } from "../i18n";
import { waitingSince } from "./conversation";
import { useElapsed } from "./elapsed";
import type { StageCompletedData } from "./events";
import { PREPARE, type RunState } from "./run-reducer";

export interface Progress {
  kind: string;
  sinceMs: number;
  total?: number;
  retrying?: string;
}

const SLOW_MS = 10_000;
const BRIEF_MS = 500;
const USUALLY_BRIEF = new Set(["queue", "sandbox", "finish"]);

export function progressOf(live: RunState): Progress | undefined {
  if (live.status !== "running") return undefined;
  const stage = live.stages.at(-1);
  const answering = stage?.name === PREPARE && live.waitingSinceMs === undefined;
  if (stage && !answering) return { kind: stage.name, sinceMs: stage.sinceMs, total: stage.total };
  const sinceMs = waitingSince(live);
  return sinceMs === undefined ? undefined : { kind: "model", sinceMs, retrying: live.retrying };
}

function again(reason: string): string {
  switch (reason) {
    case "too_long":
      return t("progress.againShorter");
    case "max_output":
      return t("progress.againLonger");
    case "empty":
      return t("progress.againEmpty");
    default:
      return t("progress.again");
  }
}

function doing({ kind, total, retrying }: Progress, elapsedMs: number): string {
  if (retrying) return again(retrying);
  switch (kind) {
    case "send":
      return t("progress.send");
    case "queue":
      return t("progress.queue");
    case "select":
      return total ? t("progress.select", { count: total }) : t("progress.selectSome");
    case "sandbox":
      return t("progress.sandbox");
    case "finish":
      return t("progress.finish");
    case "model":
      return elapsedMs < SLOW_MS ? t("progress.model") : t("progress.modelSlow");
    default:
      return t("progress.prepare");
  }
}

export function progressText(progress: Progress, elapsedMs: number): string {
  const secs = Math.floor(elapsedMs / 1000);
  return doing(progress, elapsedMs) + (secs >= 1 ? t("progress.seconds", { secs }) : "");
}

export function useProgressText(progress: Progress): string | undefined {
  const [shown, setShown] = useState(USUALLY_BRIEF.has(progress.kind) ? undefined : progress);
  const { kind, sinceMs, total, retrying } = progress;
  const atOnce = shown ? shown.kind === kind : !USUALLY_BRIEF.has(kind);
  useEffect(() => {
    const next = { kind, sinceMs, total, retrying };
    if (atOnce) {
      setShown(next);
      return;
    }
    const id = setTimeout(() => setShown(next), BRIEF_MS);
    return () => clearTimeout(id);
  }, [kind, sinceMs, total, retrying, atOnce]);
  const elapsed = useElapsed(shown?.sinceMs ?? sinceMs, true);
  return shown && progressText(shown, elapsed);
}

export function loadedLabels({ skills = [], mcp = [] }: StageCompletedData): string[] {
  return [...skills.map((s) => s.title), ...mcp.map((m) => t("progress.loadedTools", { name: m.title, count: m.tools }))];
}
