"use client";

import { copyText, errorText, Icon } from "@atlas/ui";
import { App as AntdApp, Button, Input, Popover, Tooltip } from "antd";
import { useState } from "react";

import { t } from "../i18n";
import { useSetFeedback, useThreadFeedback, type Rating } from "../api/feedback";
import { FEEDBACK_REASONS, type FeedbackReason } from "../lib/labels";
import styles from "./chat.module.css";

export interface MessageActionsProps {
  threadId: string;
  messageId: string;
  text: string;
  feedback: boolean;
  onRegenerate?: () => void;
}

export function MessageActions({ threadId, messageId, text, feedback, onRegenerate }: MessageActionsProps) {
  const { message } = AntdApp.useApp();
  const fbQ = useThreadFeedback(threadId, feedback);
  const setFb = useSetFeedback(threadId);
  const mine = fbQ.data?.[messageId];
  const [askOpen, setAskOpen] = useState(false);
  const [reasons, setReasons] = useState<FeedbackReason[]>([]);
  const [comment, setComment] = useState("");

  const rate = (rating: Rating | null, extra?: { reasons: FeedbackReason[]; comment: string }) =>
    setFb.mutate(
      { messageId, rating, ...extra },
      { onError: (e) => message.error(errorText(e, t("message.submitFailed"))) },
    );

  const copy = async () => {
    if (await copyText(text)) message.success(t("common.copied"));
    else message.warning(t("message.copyFailed"));
  };

  const dislikeForm = (
    <div style={{ width: 300 }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
        {FEEDBACK_REASONS.map(({ value: r, label }) => {
          const on = reasons.includes(r);
          return (
            <Button
              key={r}
              size="small"
              type={on ? "primary" : "default"}
              ghost={on}
              onClick={() => setReasons(on ? reasons.filter((x) => x !== r) : [...reasons, r])}
            >
              {label}
            </Button>
          );
        })}
      </div>
      <Input.TextArea
        rows={2}
        style={{ marginTop: 10 }}
        placeholder={t("message.feedbackNote")}
        value={comment}
        onChange={(e) => setComment(e.target.value)}
        maxLength={2000}
      />
      <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, marginTop: 10 }}>
        <Button size="small" onClick={() => setAskOpen(false)}>
          {t("common.skip")}
        </Button>
        <Button
          size="small"
          type="primary"
          onClick={() => {
            rate("down", { reasons, comment: comment.trim() });
            setAskOpen(false);
            message.success(t("message.thanks"));
          }}
        >
          {t("common.submit")}
        </Button>
      </div>
    </div>
  );

  return (
    <div className={styles.msgActions}>
      <Tooltip title={t("common.copy")}>
        <button type="button" className={styles.iconBtn} onClick={() => void copy()} aria-label={t("common.copy")}>
          <Icon name="copy" size={15} />
        </button>
      </Tooltip>
      {onRegenerate && (
        <Tooltip title={t("message.regenerateHint")}>
          <button type="button" className={styles.iconBtn} onClick={onRegenerate} aria-label={t("message.regenerate")}>
            <Icon name="refresh" size={15} />
          </button>
        </Tooltip>
      )}
      {feedback && (
        <>
          <Tooltip title={t("message.helpful")}>
            <button
              type="button"
              className={`${styles.iconBtn} ${mine?.rating === "up" ? styles.iconBtnOn : ""}`}
              aria-pressed={mine?.rating === "up"}
              onClick={() => rate(mine?.rating === "up" ? null : "up")}
              aria-label={t("message.helpful")}
            >
              <Icon name="like" size={15} />
            </button>
          </Tooltip>
          <Popover
            open={askOpen}
            onOpenChange={(o) => !o && setAskOpen(false)}
            trigger="click"
            title={t("message.whatsWrong")}
            content={dislikeForm}
          >
            <Tooltip title={t("message.notHelpful")}>
              <button
                type="button"
                className={`${styles.iconBtn} ${mine?.rating === "down" ? styles.iconBtnOn : ""}`}
                aria-pressed={mine?.rating === "down"}
                onClick={() => {
                  if (mine?.rating === "down") return rate(null);
                  rate("down");
                  setReasons([]);
                  setComment("");
                  setAskOpen(true);
                }}
                aria-label={t("message.notHelpful")}
              >
                <Icon name="dislike" size={15} />
              </button>
            </Tooltip>
          </Popover>
        </>
      )}
    </div>
  );
}
