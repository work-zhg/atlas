"use client";

import { useEffect } from "react";

import { t } from "@/i18n";
import { useThread } from "@/api/threads";
import { Icon } from "@atlas/ui";
import { BrowserView } from "@atlas/chat-ui/src/chat/BrowserView";

import styles from "./browser.module.css";

export function BrowserPage({ threadId }: { threadId: string }) {
  const threadQ = useThread(threadId);
  const title = threadQ.data?.title || t("agent.chat");
  useEffect(() => {
    document.title = t("browser.pageTitle", { title });
  }, [title]);

  return (
    <div className={styles.page}>
      <header className={styles.head}>
        <Icon name="globe" size={16} style={{ color: "var(--fg-3)", flex: "none" }} />
        <span className={styles.title}>{title}</span>
        <span className={styles.meta}>{t("browser.viewOnlyHint")}</span>
      </header>
      <div className={styles.body}>
        <BrowserView threadId={threadId} interactive={false} height="calc(100% - var(--s-3))" />
      </div>
    </div>
  );
}
