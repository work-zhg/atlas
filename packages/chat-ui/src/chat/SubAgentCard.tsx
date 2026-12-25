"use client";

import { Icon } from "@atlas/ui";
import { Alert, Tag } from "antd";
import type { ReactNode } from "react";

import { durationMs } from "../lib/format";
import type { RunState, SubagentRun } from "../lib/run-reducer";
import { avatarBackground, avatarLetter } from "../lib/avatar";
import styles from "./chat.module.css";

const STATUS: Record<SubagentRun["status"], { color: string; label: string }> = {
  running: { color: "processing", label: "执行中" },
  ok: { color: "success", label: "已完成" },
  error: { color: "error", label: "失败" },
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
          {run.status === "running" ? "执行中" : durationMs(run.durationMs)}
        </span>
      </summary>

      <div className={styles.saBody}>
        {(run.task || !hasProcess) && (
          <>
            <p className={styles.saLabel}>委派任务</p>
            <p className={styles.saText}>{run.task || "（未提供任务描述）"}</p>
          </>
        )}

        {hasProcess && (
          <>
            <p className={styles.saLabel}>过程</p>
            <div className={styles.saProcess}>{children}</div>
          </>
        )}

        {sub?.status === "failed" && sub.error && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: "var(--s-3)" }}
            message="没有完成"
            description={sub.error.message}
          />
        )}
        {sub?.status === "cancelled" && (
          <Alert type="info" showIcon style={{ marginTop: "var(--s-3)" }} message="已取消" />
        )}

        {run.result && !spoke && (
          <>
            <p className={styles.saLabel}>返回结果</p>
            <p className={styles.saText}>{run.result}</p>
          </>
        )}
      </div>
    </details>
  );
}
