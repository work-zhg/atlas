"use client";

import { ErrorBox, errorText, Icon } from "@atlas/ui";
import { App, Badge, Button, Popover, Skeleton } from "antd";
import Link from "next/link";
import { useState } from "react";

import { type Notification, useMarkRead, useNotifications } from "@/api/notifications";
import { t } from "@/i18n";
import { toMinute } from "@/lib/time";

import styles from "./notifications.module.css";
import { NotificationTag } from "./tags";
import { headline, hrefOf } from "./words";

const LATEST = 5;

function Latest({ unread, onLeave }: { unread: number; onLeave: () => void }) {
  const { message } = App.useApp();
  const listQ = useNotifications(1, LATEST, {});
  const mark = useMarkRead();
  const read = (ids?: string[]) => mark.mutate(ids, { onError: (e) => message.error(errorText(e)) });
  const open = (one: Notification) => {
    if (!one.read) read([one.id]);
    onLeave();
  };
  return (
    <div className={styles.latest}>
      <header>
        <b>{t("notify.title")}</b>
        <Button size="small" type="link" disabled={!unread} onClick={() => read()}>
          {t("notify.markAllRead")}
        </Button>
      </header>
      {listQ.isPending && <Skeleton active title={false} paragraph={{ rows: 4 }} style={{ padding: 12 }} />}
      <ErrorBox error={listQ.isLoadingError ? listQ.error : null} onRetry={() => void listQ.refetch()} />
      {listQ.data?.total === 0 && <p className={styles.nothing}>{t("notify.none")}</p>}
      {listQ.data?.data.map((one) => (
        <Link key={one.id} href={hrefOf(one)} className={styles.row} onClick={() => open(one)}>
          <span>
            <NotificationTag notification={one} />
            <b>{headline(one)}</b>
            {!one.read && <span className={styles.dot} role="img" aria-label={t("notify.unread")} />}
          </span>
          <span className={styles.faint}>
            {one.title} · {toMinute(one.sent_at)}
          </span>
        </Link>
      ))}
      <Link href="/notifications" className={styles.all} onClick={onLeave}>
        {t("notify.viewAll")}
      </Link>
    </div>
  );
}

export function Bell({ unread, className }: { unread: number; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover
      open={open}
      onOpenChange={setOpen}
      trigger="click"
      placement="bottomRight"
      arrow={false}
      styles={{ body: { padding: 0 } }}
      destroyOnHidden
      content={<Latest unread={unread} onLeave={() => setOpen(false)} />}
    >
      <button type="button" className={className} title={t("notify.title")} aria-label={unread ? t("notify.unreadCount", { count: unread }) : t("notify.title")}>
        <Badge count={unread} size="small" overflowCount={99}>
          <Icon name="bell" size={17} style={{ color: "var(--fg-2)" }} />
        </Badge>
      </button>
    </Popover>
  );
}
