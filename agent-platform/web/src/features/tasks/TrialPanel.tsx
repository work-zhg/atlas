"use client";

import { errorText, Icon } from "@atlas/ui";
import { ThreadConversation } from "@atlas/chat-ui/src/chat/ThreadConversation";
import { Alert, Button } from "antd";

import studio from "@/features/editor/studio.module.css";
import { t } from "@/i18n";
import { BASE_PATH } from "@/lib/http";

export function TrialPanel({
  threadId,
  error,
  busy,
  actsForMe,
  onTry,
}: {
  threadId: string | null | undefined;
  error: Error | null;
  busy: boolean;
  actsForMe: boolean;
  onTry: () => void;
}) {
  return (
    <aside className={studio.preview} aria-label={t("task.trial")}>
      <div className={studio.previewHead}>
        <b>{t("task.trial")}</b>
        <span style={{ flex: 1 }} />
        {threadId && (
          <>
            <Button size="small" type="text" icon={<Icon name="external" size={14} />} href={`${BASE_PATH}/chat/${threadId}`} target="_blank" rel="noopener noreferrer">
              {t("task.openTrial")}
            </Button>
            <Button size="small" icon={<Icon name="refresh" size={14} />} loading={busy} onClick={onTry}>
              {t("task.tryAgain")}
            </Button>
          </>
        )}
      </div>
      {threadId && error && <Alert type="error" showIcon message={errorText(error)} style={{ margin: 12 }} />}
      <div className={studio.previewBody}>
        {threadId ? (
          <ThreadConversation key={threadId} threadId={threadId} hideHeader hideModePicker />
        ) : (
          <div className={studio.previewEmpty}>
            <Icon name="play" size={28} style={{ color: "var(--primary)" }} />
            <div style={{ fontSize: 13, marginTop: 10, maxWidth: 320 }}>{t("task.trialNote")}</div>
            {actsForMe && <Alert type="warning" showIcon message={t("task.trialActs")} style={{ marginTop: 14, textAlign: "left" }} />}
            {error && <Alert type="error" showIcon message={errorText(error)} style={{ marginTop: 14, textAlign: "left" }} />}
            <Button style={{ marginTop: 16 }} icon={<Icon name="play" size={14} />} loading={busy} onClick={onTry}>
              {t("task.tryOnce")}
            </Button>
          </div>
        )}
      </div>
    </aside>
  );
}
