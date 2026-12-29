"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Input, Tag } from "antd";
import { useState } from "react";

import { t } from "../i18n";
import {
  useDeclineTakeover,
  useHandBackTakeover,
  useOpenTakeover,
  type TakeoverLogin,
} from "../api/browser";
import { useApprovalStillPending } from "../api/runs";
import type { TakeoverArgs, TakeoverSettledData } from "../lib/events";
import type { PendingApproval } from "../lib/run-reducer";
import { BrowserView } from "./BrowserView";
import styles from "./chat.module.css";
import { useConversationReadOnly } from "./readOnly";

interface Props {
  approval: PendingApproval;
  waiting: boolean;
  settled?: TakeoverSettledData;
}

interface Done {
  decision: "approved" | "rejected";
  login?: TakeoverLogin | null;
}

export function TakeoverCard({ approval, waiting, settled }: Props) {
  const args = (approval.args ?? {}) as Partial<TakeoverArgs>;
  const readOnly = useConversationReadOnly();
  const open = useOpenTakeover();
  const handBack = useHandBackTakeover();
  const decline = useDeclineTakeover();
  const [threadId, setThreadId] = useState<string>();
  const [note, setNote] = useState("");
  const [done, setDone] = useState<Done | null>(null);
  const stillPending = useApprovalStillPending(
    waiting && !done && !settled ? approval.runId : undefined,
    approval.approvalId,
  );
  const pending =
    waiting && !done && !settled && (stillPending.data === true || stillPending.isError);
  const canAct = pending && !readOnly;
  const closedElsewhere = waiting && !done && !settled && stillPending.isSuccess && !stillPending.data;
  const busy = open.isPending || handBack.isPending || decline.isPending;
  const error = open.error ?? handBack.error ?? decline.error;

  const target = approval.runId ? { runId: approval.runId, approvalId: approval.approvalId } : null;
  const onConflict = (err: Error) => {
    if (err instanceof ApiError && err.status === 409) void stillPending.refetch();
  };

  const doOpen = () => {
    if (!target) return;
    open.mutate(target, { onSuccess: (r) => setThreadId(r.thread_id), onError: onConflict });
  };
  const doHandBack = () => {
    if (!target) return;
    handBack.mutate(
      { ...target, note },
      { onSuccess: (r) => setDone({ decision: "approved", login: r.login }), onError: onConflict },
    );
  };
  const doDecline = () => {
    if (!target) return;
    decline.mutate(
      { ...target, note },
      { onSuccess: () => setDone({ decision: "rejected" }), onError: onConflict },
    );
  };

  const result = settled
    ? { decision: settled.decision, login: settled.login, note: settled.note }
    : done
      ? { decision: done.decision, login: done.login, note: note.trim() || undefined }
      : null;

  let status: { color: string; label: string };
  if (result?.decision === "approved") status = { color: "success", label: t("takeover.handedBack") };
  else if (result?.decision === "rejected") status = { color: "default", label: t("takeover.declined") };
  else if (result) status = { color: "default", label: t("takeover.expired") };
  else if (canAct) status = { color: "warning", label: threadId ? t("takeover.actInView") : t("takeover.waitingForYou") };
  else if (pending) status = { color: "warning", label: t("takeover.waiting") };
  else if (closedElsewhere) status = { color: "default", label: t("card.handled") };
  else if (!waiting) status = { color: "default", label: t("card.ended") };
  else status = { color: "default", label: t("card.checking") };

  return (
    <div className={`${styles.approval} ${canAct ? styles.approvalActive : ""}`}>
      <div className={styles.approvalHead}>
        <span className={styles.saName}>{t("takeover.needsYou")}</span>
        <Tag color={status.color} style={{ marginInlineEnd: 0, marginLeft: "auto" }}>
          {status.label}
        </Tag>
      </div>

      <div className={styles.saBody}>
        <p className={styles.saText}>{args.reason || t("takeover.defaultReason")}</p>
        {args.url && <p className={styles.takeoverUrl}>{args.url}</p>}

        {result ? (
          <p className={styles.saText} style={{ marginTop: 8 }}>
            {resultText(result)}
          </p>
        ) : canAct ? (
          <>
            {threadId && <BrowserView threadId={threadId} interactive />}
            {threadId && (
              <Input.TextArea
                className={styles.approvalFeedback}
                autoSize={{ minRows: 1, maxRows: 3 }}
                maxLength={500}
                placeholder={t("takeover.notePlaceholder")}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            )}
            <div className={styles.approvalActions}>
              <span className={styles.approvalHint}>
                {threadId
                  ? t("takeover.actHint")
                  : t("takeover.openHint")}
              </span>
              <Button loading={decline.isPending} disabled={busy} onClick={doDecline}>
                {t("takeover.decline")}
              </Button>
              {threadId ? (
                <Button type="primary" loading={handBack.isPending} disabled={busy} onClick={doHandBack}>
                  {t("takeover.handBack")}
                </Button>
              ) : (
                <Button type="primary" loading={open.isPending} disabled={busy} onClick={doOpen}>
                  {t("takeover.open")}
                </Button>
              )}
            </div>
          </>
        ) : null}

        {error && !result && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 12 }}
            message={open.error ? t("takeover.openFailed") : t("card.submitFailed")}
            description={errorText(error)}
          />
        )}
      </div>
    </div>
  );
}

function resultText(r: { decision: string; login?: TakeoverLogin | null; note?: string }): string {
  if (r.decision === "approved") {
    const saved = r.login?.saved === false
      ? t("takeover.loginNotSaved")
      : r.login?.sites?.length
        ? t("takeover.loginSaved", { sites: r.login.sites.join(t("common.listSeparator")) })
        : "";
    return t("takeover.resultHandedBack", { saved, note: r.note ? t("takeover.yourNote", { note: r.note }) : "" });
  }
  if (r.decision === "rejected") return t("takeover.resultDeclined", { note: r.note ? t("takeover.declineNote", { note: r.note }) : "" });
  return t("takeover.resultExpired");
}
