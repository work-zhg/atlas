"use client";

import { Icon } from "@atlas/ui";

import { t } from "../i18n";
import { Markdown } from "../components/Markdown";
import type { TaskNotice } from "../lib/events";
import styles from "./chat.module.css";

const STATE: Record<TaskNotice["state"], string> = {
  kept: t("taskNotice.kept"),
  told: t("taskNotice.told"),
  trial: t("taskNotice.trial"),
  full: t("taskNotice.full"),
  closed: t("taskNotice.closed"),
};

export function TaskNoticeCard({ notice }: { notice: TaskNotice }) {
  return (
    <section className={styles.taskNotice} aria-label={t("taskNotice.title")}>
      <header>
        <Icon name="bell" size={14} />
        <b>{notice.title}</b>
        <span>{STATE[notice.state]}</span>
      </header>
      {notice.body && <Markdown>{notice.body}</Markdown>}
    </section>
  );
}
