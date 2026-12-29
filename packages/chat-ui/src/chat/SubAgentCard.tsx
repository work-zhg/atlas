"use client";

import { Icon } from "@atlas/ui";
import { Alert, Tag } from "antd";
import type { ReactNode } from "react";

import { t } from "../i18n";
import { durationMs } from "../lib/format";
import type { RunState, SubagentRun } from "../lib/run-reducer";
import { avatarBackground, avatarLetter } from "../lib/avatar";
import styles from "./chat.module.css";

const STATUS: Record<SubagentRun["status"], { color: string; label: string }> = {
  running: { color: "processing", label: t("subAgent.running") },
  ok: { color: "success", label: t("common.completed") },
  error: { color: "error", label: t("common.failed") },
};

export function SubAgentCard({
  run,
  sub,
  children,
}: {
  run: SubagentRun;
  sub?: RunState;
  children?: ReactNode;
}) {
  const status = STATUS[run.status];
  const hasProcess = (sub?.timeline.length ?? 0) > 0;
  const spoke = sub?.timeline.some((t) => t.kind === "text") ?? false;

  return (
    <details className={styles.subagent} open={run.status === "running"}>
      <summary>
        <Icon name="right" size={12} className={styles.caret} />
        <span
          className={styles.agentAvatar}
          style={{
            width: 18,
            height: 18,
            fontSize: 9,
            borderRadius: 4,
            background: avatarBackground("research"),
          }}
          aria-hidden="true"
        >
          {avatarLetter(run.name)}
        </span>
        <span className={styles.saName}>{run.name}</span>
        {run.title && run.title !== run.task && (
          <span className={styles.saTitle} title={run.title}>
            {run.title}
          </span>
        )}
        <Tag color={status.color} style={{ marginInlineEnd: 0 }}>
          {status.label}
        </Tag>
        <span className={styles.toolCost} style={{ marginLeft: "auto" }}>
          {run.status === "running" ? t("subAgent.running") : durationMs(run.durationMs)}
        </span>
      </summary>

      <div className={styles.saBody}>
        {(run.task || !hasProcess) && (
          <>
            <p className={styles.saLabel}>{t("subAgent.delegate")}</p>
            <p className={styles.saText}>{run.task || t("subAgent.noDescription")}</p>
          </>
        )}

        {hasProcess && (
          <>
            <p className={styles.saLabel}>{t("subAgent.process")}</p>
            <div className={styles.saProcess}>{children}</div>
          </>
        )}

        {sub?.status === "failed" && sub.error && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: "var(--s-3)" }}
            message={t("subAgent.incomplete")}
            description={sub.error.message}
          />
        )}
        {sub?.status === "cancelled" && (
          <Alert type="info" showIcon style={{ marginTop: "var(--s-3)" }} message={t("common.canceled")} />
        )}

        {run.result && !spoke && (
          <>
            <p className={styles.saLabel}>{t("subAgent.returned")}</p>
            <p className={styles.saText}>{run.result}</p>
          </>
        )}
      </div>
    </details>
  );
}
