"use client";

import { Icon, type IconName } from "@atlas/ui";
import { useEffect, useRef, useState } from "react";

import { t } from "../i18n";
import type { ToolCall } from "../lib/run-reducer";
import { useToolSteps } from "../api/tools";
import { isFailed, stepDuration, stepsTitle, stepView } from "../lib/steps";
import styles from "./chat.module.css";
import { MemoryNotice } from "./MemoryNotice";

const isAutoDenied = (call: ToolCall) => call.errorKind === "auto_mode_denied";

function json(v: unknown): string {
  try {
    return JSON.stringify(v, null, 2);
  } catch {
    return String(v);
  }
}

function detail(call: ToolCall): string {
  const parts: string[] = [];
  if (call.args !== undefined && !(call.args && typeof call.args === "object" && Object.keys(call.args).length === 0)) {
    parts.push(t("step.args", { args: json(call.args) }));
  } else if (call.argsPreview) {
    parts.push(t("step.args", { args: call.argsPreview }));
  }
  if (call.status === "error" && !isFailed(call)) {
    const why = call.error ?? call.resultPreview;
    if (why) parts.push(why);
  } else if (call.status === "error") {
    parts.push(t("step.failed", { error: call.error ?? call.resultPreview ?? t("step.noReason") }));
  } else if (call.resultPreview) {
    parts.push(t("step.result", { result: call.resultPreview }));
  } else if (call.result !== undefined) {
    parts.push(t("step.result", { result: json(call.result) }));
  } else if (call.status === "running") {
    parts.push(t("step.inProgress"));
  }
  return parts.join("\n\n") || t("step.noDetails");
}

function Step({ call, live }: { call: ToolCall; live: boolean }) {
  const [open, setOpen] = useState(false);
  const v = stepView(call, useToolSteps());
  const denied = isAutoDenied(call);
  const running = live && call.status === "running";
  const failed = isFailed(call) && !denied;
  const iconClass = failed ? styles.stepIconErr : denied || call.outcome === "unknown" ? styles.stepIconWarn : "";
  return (
    <div className={styles.step}>
      <button type="button" className={styles.stepRow} onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <span className={`${styles.stepIcon} ${iconClass}`}>
          <Icon name={failed ? "x" : (v.icon as IconName)} size={14} />
        </span>
        <span className={styles.stepLabel}>{v.label}</span>
        <span className={styles.stepTarget} title={v.target}>
          {v.target}
        </span>
        {denied && (
          <span className={styles.toolDenied} title={t("step.blockedHint")}>
            {t("step.blocked", { reason: call.deniedReason ? t("step.blockedReason", { deniedReason: call.deniedReason }) : "" })}
          </span>
        )}
        {!denied && call.outcome === "not_run" && <span className={styles.stepNotRun}>{t("step.notRun")}</span>}
        {call.outcome === "unknown" && (
          <span className={styles.toolDenied} title={t("step.unknownHint")}>
            {t("step.unknown")}
          </span>
        )}
        {call.fallbackApplied && <span className={styles.toolDenied}>{t("step.fallback")}</span>}
        <span className={styles.stepTime}>{running ? <span className={styles.spin} /> : stepDuration(call.durationMs)}</span>
      </button>
      {open && <div className={styles.stepDetail}>{detail(call)}</div>}
      {call.artifact?.memory && <MemoryNotice memory={call.artifact.memory} />}
    </div>
  );
}

export function Steps({ calls, live }: { calls: ToolCall[]; live: boolean }) {
  const vocab = useToolSteps();
  const running = live && calls.some((c) => c.status === "running");
  const failed = calls.some((c) => (isFailed(c) || c.outcome === "unknown") && !isAutoDenied(c));
  const [open, setOpen] = useState(running);
  const touched = useRef(false);
  useEffect(() => {
    if (!touched.current) setOpen(running);
  }, [running]);

  return (
    <div className={styles.steps}>
      <button
        type="button"
        className={styles.stepsHead}
        aria-expanded={open}
        onClick={() => {
          touched.current = true;
          setOpen((o) => !o);
        }}
      >
        {running ? (
          <span className={styles.spin} />
        ) : (
          <Icon name={failed ? "alert" : "check"} size={15} style={{ color: failed ? "var(--warning)" : "var(--fg-3)" }} />
        )}
        <span style={{ minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          {stepsTitle(calls, vocab, live)}
        </span>
        <Icon name={open ? "down" : "right"} size={14} style={{ marginLeft: "auto", color: "var(--fg-4)", flex: "none" }} />
      </button>
      {open && (
        <div className={styles.stepsBody}>
          {calls.map((c) => (
            <Step key={c.callId} call={c} live={live} />
          ))}
        </div>
      )}
    </div>
  );
}
