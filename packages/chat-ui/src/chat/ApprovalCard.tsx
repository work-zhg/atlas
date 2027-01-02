"use client";

import { errorText, Rich } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Input, Tag } from "antd";
import { useState } from "react";

import { t } from "../i18n";
import { useApprovalStillPending, useDecideApproval, useSettledApproval } from "../api/runs";
import { Markdown } from "../components/Markdown";
import { type ArgField, argFields, knownCall } from "../lib/approval-args";
import type { ApprovalOrder } from "../lib/conversation";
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
  order: ApprovalOrder;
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

export function ApprovalCard({ approval, waiting, order }: Props) {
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

  const open = waiting && !mine && !closedElsewhere;
  const skipped = order.notRun && decided?.decision !== "rejected";

  let status: { color: string; label: string };
  if (skipped) {
    status = { color: "default", label: decided ? t("approval.approvedNotRun") : t("step.notRun") };
  } else if (decided?.decision === "approved" && order.behind) {
    status = { color: "processing", label: t("approval.approvedBehind") };
  } else if (decided?.decision === "approved") {
    status = {
      color: "success",
      label: decided.mode ? t("approval.approvedMode", { mode: APPROVAL_MODE_LABEL[decided.mode] }) : t("approval.approved"),
    };
  } else if (decided) status = { color: "error", label: isPlan ? t("approval.sentBack") : t("common.rejected") };
  else if (canDecide) status = { color: "warning", label: t("approval.waitingForYou") };
  else if (pending) status = { color: "warning", label: t("card.pending") };
  else if (settled?.decision === "expired") status = { color: "default", label: t("approval.expired") };
  else if (closedElsewhere) status = { color: "default", label: t("card.handled") };
  else if (!waiting) status = { color: "default", label: t("card.ended") };
  else status = { color: "default", label: t("card.checking") };

  return (
    <div className={`${styles.approval} ${canDecide ? styles.approvalActive : ""}`}>
      <div className={styles.approvalHead}>
        <span className={styles.saName}>{titleOf(isPlan, open)}</span>
        {!isPlan && <span style={{ color: "var(--fg-2)" }}>{toolLabel(approval.toolName, vocab)}</span>}
        <Tag color={status.color} style={{ marginInlineEnd: 0, marginLeft: "auto" }}>
          {status.label}
        </Tag>
      </div>

      <div className={styles.saBody}>
        {approval.reason && !isPlan && <p className={styles.saText}>{approval.reason}</p>}
        {isPlan ? <PlanView args={approval.args} /> : <ArgsView name={approval.toolName} args={approval.args} />}

        {skipped && order.afterFailure && <p className={styles.approvalNote}>{t("approval.afterFailure")}</p>}

        {canDecide && approval.acceptsFeedback && (
          <Input.TextArea
            className={styles.approvalFeedback}
            autoSize={{ minRows: 1, maxRows: 4 }}
            maxLength={4000}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder={
              isPlan
                ? t("approval.planFeedbackHint")
                : t("approval.rejectReasonHint")
            }
          />
        )}

        {canDecide && (
          <div className={styles.approvalActions}>
            <span className={styles.approvalHint}>
              {isPlan
                ? t("approval.planApproveNote")
                : order.following > 0 && t("approval.rejectStops", { count: order.following })}
            </span>
            <Button danger loading={decide.isPending} onClick={() => submit("rejected")}>
              {isPlan ? (feedback.trim() ? t("approval.suggestChanges") : t("approval.disapprove")) : t("common.reject")}
            </Button>
            {isPlan ? (
              approval.executionModes.map((mode) => (
                <Button
                  key={mode}
                  type={mode === approval.executionModes.at(-1) ? "primary" : "default"}
                  loading={decide.isPending}
                  onClick={() => submit("approved", mode as ExecutionMode)}
                >
                  {t("approval.approveMode", { mode: APPROVAL_MODE_LABEL[mode] })}
                </Button>
              ))
            ) : (
              <Button type="primary" loading={decide.isPending} onClick={() => submit("approved")}>
                {t("approval.approve")}
              </Button>
            )}
          </div>
        )}

        {decide.isError && !decided && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 12 }}
            message={t("card.submitFailed")}
            description={errorText(decide.error)}
          />
        )}
      </div>
    </div>
  );
}

function titleOf(isPlan: boolean, open: boolean): string {
  if (isPlan) return open ? t("approval.planPending") : t("approval.plan");
  return open ? t("approval.needsYou") : t("approval.operation");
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
            <Rich>{t.rich("approval.writeFile", { path: <code>{path}</code>, count: content.length.toLocaleString() })}</Rich>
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
          {a.replace_all === true && <Tag style={{ marginLeft: 6 }}>{t("approval.replaceAll")}</Tag>}
          <p className={styles.saLabel}>{t("approval.before")}</p>
          <pre className={`${styles.approvalCode} ${styles.approvalBefore}`}>{before}</pre>
          <p className={styles.saLabel}>{t("approval.after")}</p>
          <pre className={`${styles.approvalCode} ${styles.approvalAfter}`}>{after}</pre>
        </div>
      );
    }
    case "delete": {
      if (path === undefined) break;
      return (
        <p className={styles.approvalArgs}>
          <Rich>{t.rich("approval.deletePath", { path: <code>{path}</code> })}</Rich>
        </p>
      );
    }
    case "task": {
      const brief = text(a, "prompt");
      if (brief === undefined) break;
      return (
        <div className={styles.approvalArgs}>
          <p className={styles.saLabel}>{t("approval.delegateTo")}</p>
          <Tag style={{ marginInlineEnd: 6 }}>{text(a, "subagent_type")}</Tag>
          {text(a, "description")}
          <p className={styles.saLabel}>{t("approval.taskBrief")}</p>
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
  return <FieldList fields={fields} />;
}

function FieldList({ fields }: { fields: ArgField[] }) {
  return (
    <dl className={styles.approvalFields}>
      {fields.map((f, i) => (
        <div key={i} className={f.fields?.length ? styles.approvalGroup : undefined}>
          <dt>{f.label}</dt>
          <dd>{f.fields?.length ? <FieldList fields={f.fields} /> : f.text}</dd>
        </div>
      ))}
    </dl>
  );
}
