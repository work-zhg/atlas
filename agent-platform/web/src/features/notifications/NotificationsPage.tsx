"use client";

import { EmptyState, ErrorBox, errorText, ListToolbar, PageHead, PAGE_SIZE, usePaging } from "@atlas/ui";
import { App, Button, Pagination, Segmented, Skeleton } from "antd";
import Link from "next/link";
import { useState } from "react";

import { type Notification, type NotificationKind, useMarkRead, useNotifications, useUnread } from "@/api/notifications";
import { Markdown } from "@/components/Markdown";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { toMinute } from "@/lib/time";

import { Delivered } from "./Delivered";
import styles from "./notifications.module.css";
import { NotificationState, NotificationTag } from "./tags";
import { hrefOf } from "./words";

type Shown = "all" | "unread" | Extract<NotificationKind, "waiting" | "failed">;

const SHOWN: { value: Shown; label: string }[] = [
  { value: "all", label: t("common.all") },
  { value: "unread", label: t("notify.unread") },
  { value: "waiting", label: t("fire.waiting") },
  { value: "failed", label: t("common.failed") },
];

function filterOf(shown: Shown): { kind?: NotificationKind; unread?: boolean } {
  if (shown === "all") return {};
  return shown === "unread" ? { unread: true } : { kind: shown };
}

function Card({ notification, onRead }: { notification: Notification; onRead: () => void }) {
  const { items, title, settled_at, read, sent_at, link, kind } = notification;
  const waiting = kind === "waiting" && !settled_at;
  return (
    <article className={styles.card} data-unread={read ? undefined : 1} aria-label={title}>
      <header>
        {!read && <span className={styles.dot} role="img" aria-label={t("notify.unread")} />}
        <NotificationTag notification={notification} />
        <b>{title}</b>
        <span className={styles.faint}>{toMinute(sent_at)}</span>
        {settled_at && (
          <span className={styles.settled}>
            <NotificationState notification={notification} />
          </span>
        )}
      </header>
      {items.map((one, i) => (
        <section key={one.key || i}>
          <h4>{one.title}</h4>
          {one.body && <Markdown>{one.body}</Markdown>}
        </section>
      ))}
      <Delivered notification={notification} />
      <footer>
        <Link href={hrefOf(notification)} onClick={() => !read && onRead()}>
          <Button size="small" type={waiting ? "primary" : "default"} tabIndex={-1}>
            {waiting ? t("task.handle") : link ? t("notify.openTask") : t("notify.openChat")}
          </Button>
        </Link>
        {!read && (
          <Button size="small" type="text" onClick={onRead}>
            {t("notify.markRead")}
          </Button>
        )}
      </footer>
    </article>
  );
}

export function NotificationsPage() {
  const { message } = App.useApp();
  const [shown, setShown] = useState<Shown>("all");
  const paging = usePaging(shown);
  const listQ = useNotifications(paging.page, PAGE_SIZE, filterOf(shown));
  const unread = useUnread().data?.unread ?? 0;
  const mark = useMarkRead();
  const read = (ids?: string[]) => mark.mutate(ids, { onError: (e) => message.error(errorText(e)) });
  return (
    <PageFrame
      head={
        <PageHead
          title={t("notify.title")}
          extra={
            <>
              <Button disabled={!unread} loading={mark.isPending && !mark.variables} onClick={() => read()}>
                {t("notify.markAllRead")}
              </Button>
              <Link href="/me?tab=notifications">
                <Button tabIndex={-1}>{t("notify.settings")}</Button>
              </Link>
            </>
          }
        />
      }
    >
      <ListToolbar>
        <Segmented<Shown> value={shown} options={SHOWN} onChange={setShown} />
      </ListToolbar>
      {listQ.isPending && <Skeleton active paragraph={{ rows: 8 }} />}
      <ErrorBox error={listQ.isLoadingError ? listQ.error : null} onRetry={() => void listQ.refetch()} />
      {listQ.data?.total === 0 && <EmptyState>{shown === "all" ? t("notify.none") : t("notify.noMatch")}</EmptyState>}
      <div className={styles.list}>
        {listQ.data?.data.map((one) => (
          <Card key={one.id} notification={one} onRead={() => read([one.id])} />
        ))}
      </div>
      <Pagination align="end" style={{ marginTop: 16 }} {...paging.pagination(listQ.data?.total)} />
    </PageFrame>
  );
}
