"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Input, Tag } from "antd";
import { useState } from "react";

import { useApprovalStillPending, useDecideApproval, useSettledApproval } from "../api/runs";
import { Markdown } from "../components/Markdown";
import { argFields, knownCall } from "../lib/approval-args";
import type { ApprovalMode } from "../lib/events";
import { APPROVAL_MODE_LABEL } from "../lib/labels";
import { useToolSteps } from "../api/tools";
import type { SettledApproval } from "../api/types";
import { toolLabel } from "../lib/steps";
import type { PendingApproval } from "../lib/run-reducer";
import styles from "./chat.module.css";
import { useConversationReadOnly } from "./readOnly";

interface Props {
  approval: PendingApproval;
  waiting: boolean;
}

type Decision = "approved" | "rejected";
type ExecutionMode = Exclude<ApprovalMode, "plan">;

interface Decided {
  decision: Decision;
  mode?: ExecutionMode;
}

function decidedOf(settled: SettledApproval | undefined): Decided | null {
  if (!settled || settled.decision === "expired") return null;
  const mode = settled.approval_mode;
  return { decision: settled.decision, mode: mode && mode !== "plan" ? mode : undefined };
}

export function ApprovalCard({ approval, waiting }: Props) {
  const vocab = useToolSteps();
  const readOnly = useConversationReadOnly();
  const decide = useDecideApproval();
  const [mine, setDecided] = useState<Decided | null>(null);
  const [feedback, setFeedback] = useState("");
  const stillPending = useApprovalStillPending(
    waiting && !mine ? approval.runId : undefined,
    approval.approvalId,
  );
  const pending = waiting && !mine && (stillPending.data === true || stillPending.isError);
  const canDecide = pending && !readOnly;
  const closedElsewhere = waiting && !mine && stillPending.isSuccess && !stillPending.data;
  const settled = useSettledApproval(approval.runId, approval.approvalId, !mine && (!waiting || closedElsewhere)).data;
  const decided = mine ?? decidedOf(settled);
  const isPlan = approval.kind === "plan";

  const submit = (decision: Decision, mode?: ExecutionMode) => {
    if (!approval.runId) return;
    const reason = feedback.trim();
    decide.mutate(
      {
        runId: approval.runId,
        approvalId: approval.approvalId,
        decision,
        approvalMode: mode,
        feedback: decision === "rejected" && reason ? reason : undefined,
      },
      {
        onSuccess: () => setDecided({ decision, mode }),
        onError: (err) => {
          if (err instanceof ApiError && err.status === 409) void stillPending.refetch();
        },
      },
    );
  };

  let status: { color: string; label: string };
  if (decided?.decision === "approved") {
    status = {
      color: "success",
      label: decided.mode ? `已批准 · ${APPROVAL_MODE_LABEL[decided.mode]}执行` : "已批准",
    };
  } else if (decided) status = { color: "error", label: isPlan ? "已退回修改" : "已拒绝" };
  else if (canDecide) status = { color: "warning", label: "等待你确认" };
  else if (pending) status = { color: "warning", label: "等待处理" };
  else if (settled?.decision === "expired") status = { color: "default", label: "没有处理，已过期" };
  else if (closedElsewhere) status = { color: "default", label: "已处理" };
  else if (!waiting) status = { color: "default", label: "已结束" };
  else status = { color: "default", label: "核对中…" };

  return (
    <div className={`${styles.approval} ${canDecide ? styles.approvalActive : ""}`}>
      <div className={styles.approvalHead}>
        <span className={styles.saName}>{isPlan ? "计划待批准" : "需要你确认"}</span>
        {!isPlan && <span style={{ color: "var(--fg-2)" }}>{toolLabel(approval.toolName, vocab)}</span>}
        <Tag color={status.color} style={{ marginInlineEnd: 0, marginLeft: "auto" }}>
          {status.label}
        </Tag>
      </div>

      <div className={styles.saBody}>
        {approval.reason && !isPlan && <p className={styles.saText}>{approval.reason}</p>}
        {isPlan ? <PlanView args={approval.args} /> : <ArgsView name={approval.toolName} args={approval.args} />}

        {canDecide && approval.acceptsFeedback && (
          <Input.TextArea
            className={styles.approvalFeedback}
            autoSize={{ minRows: 1, maxRows: 4 }}
            maxLength={4000}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder={
              isPlan
                ? "修改意见（可选）：退回时交给智能体，它会继续完善计划"
                : "拒绝原因（可选）：会告诉智能体为什么不行"
            }
          />
        )}

        {canDecide && (
          <div className={styles.approvalActions}>
            <span className={styles.approvalHint}>
              {isPlan
                ? "批准后按所选模式在这一轮继续执行"
                : "拒绝不会中断这轮对话，智能体会换一种方式继续"}
            </span>
            <Button danger loading={decide.isPending} onClick={() => submit("rejected")}>
              {isPlan ? (feedback.trim() ? "提修改意见" : "不批准") : "拒绝"}
            </Button>
            {isPlan ? (
              approval.executionModes.map((mode) => (
                <Button
                  key={mode}
                  type={mode === approval.executionModes.at(-1) ? "primary" : "default"}
                  loading={decide.isPending}
                  onClick={() => submit("approved", mode as ExecutionMode)}
                >
                  批准，{APPROVAL_MODE_LABEL[mode]}执行
                </Button>
              ))
            ) : (
              <Button type="primary" loading={decide.isPending} onClick={() => submit("approved")}>
                批准执行
              </Button>
            )}
          </div>
        )}

        {decide.isError && !decided && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 12 }}
            message="提交失败"
            description={errorText(decide.error)}
          />
        )}
      </div>
    </div>
  );
}

function asRecord(args: unknown): Record<string, unknown> {
  return args && typeof args === "object" ? (args as Record<string, unknown>) : {};
}

function text(a: Record<string, unknown>, key: string): string | undefined {
  const v = a[key];
  return typeof v === "string" ? v : undefined;
}

function PlanView({ args }: { args: unknown }) {
  const plan = text(asRecord(args), "plan") ?? "";
  return <Markdown className={`${styles.prose} ${styles.approvalPlan}`}>{plan}</Markdown>;
}

function ArgsView({ name, args }: { name: string; args: unknown }) {
  const a = asRecord(args);
  const path = text(a, "file_path");
  switch (name) {
    case "execute": {
      const command = text(a, "command");
      if (command === undefined) break;
      return <pre className={styles.approvalCode}>{command}</pre>;
    }
    case "write_file": {
      const content = text(a, "content");
      if (path === undefined || content === undefined) break;
      return (
        <details className={styles.approvalArgs}>
          <summary>
            <code>{path}</code> · {content.length.toLocaleString()} 字符（展开查看内容）
          </summary>
          <pre className={styles.approvalCode}>{content}</pre>
        </details>
      );
    }
    case "edit_file": {
      const before = text(a, "old_string");
      const after = text(a, "new_string");
      if (path === undefined || before === undefined || after === undefined) break;
      return (
        <div className={styles.approvalArgs}>
          <code>{path}</code>
          {a.replace_all === true && <Tag style={{ marginLeft: 6 }}>全部替换</Tag>}
          <p className={styles.saLabel}>修改前</p>
          <pre className={`${styles.approvalCode} ${styles.approvalBefore}`}>{before}</pre>
          <p className={styles.saLabel}>修改后</p>
          <pre className={`${styles.approvalCode} ${styles.approvalAfter}`}>{after}</pre>
        </div>
      );
    }
    case "delete": {
      if (path === undefined) break;
      return (
        <p className={styles.approvalArgs}>
          删除 <code>{path}</code>
        </p>
      );
    }
    case "task": {
      const brief = text(a, "prompt");
      if (brief === undefined) break;
      return (
        <div className={styles.approvalArgs}>
          <p className={styles.saLabel}>委派给</p>
          <Tag style={{ marginInlineEnd: 6 }}>{text(a, "subagent_type")}</Tag>
          {text(a, "description")}
          <p className={styles.saLabel}>任务书</p>
          <pre className={styles.approvalCode}>{brief}</pre>
        </div>
      );
    }
  }
  return <CliArgs args={a} />;
}

function CliArgs({ args }: { args: Record<string, unknown> }) {
  const known = knownCall(args);
  if (known?.name === "execute") {
    const note = text(args, "description");
    return (
      <>
        {note && <p className={styles.saText}>{note}</p>}
        <pre className={styles.approvalCode}>{text(args, "command")}</pre>
      </>
    );
  }
  if (known) return <ArgsView name={known.name} args={known.args} />;
  const fields = argFields(args);
  if (fields.length === 0) return null;
  return (
    <dl className={styles.approvalFields}>
      {fields.map((f) => (
        <div key={f.label}>
          <dt>{f.label}</dt>
          <dd>{f.text}</dd>
        </div>
      ))}
    </dl>
  );
}
