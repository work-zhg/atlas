"use client";

import { App as AntdApp, Dropdown, Input, Modal } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import { useDeleteThread, useRenameThread, useThreads } from "@/api/threads";
import type { Thread } from "@/api/types";
import styles from "@/components/shell/shell.module.css";
import { avatarBackground, avatarLetter } from "@/features/agents/avatar";
import { relativeTime } from "@/lib/format";
import { errorText, Icon, Rich, useDebounced } from "@atlas/ui";
import { appName, threadBadge } from "./threadState";

const DAY = 86_400_000;

let searchPending = false;
const SEARCH_EVENT = "atlas:search-threads";
export function openThreadSearch(): void {
  searchPending = true;
  window.dispatchEvent(new Event(SEARCH_EVENT));
}

type Origin = "direct" | "app" | "all";
const ORIGINS: Record<Origin, { title: string; label: string }> = {
  direct: { title: t("history.recent"), label: t("history.mine") },
  app: { title: t("history.fromApps"), label: t("history.fromAppsHint") },
  all: { title: t("history.all"), label: t("history.all") },
};

function groupThreads(threads: Thread[]): [string, Thread[]][] {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const since: [string, number][] = [
    [t("history.today"), today],
    [t("common.yesterday"), today - DAY],
    [t("history.last7Days"), today - 6 * DAY],
    [t("history.earlier"), -Infinity],
  ];
  const buckets = since.map(([title]): [string, Thread[]] => [title, []]);
  for (const one of threads) {
    const ts = new Date(one.updated_at).getTime();
    buckets[since.findIndex(([, from]) => ts >= from)]?.[1].push(one);
  }
  return buckets.filter(([, list]) => list.length > 0);
}

function RenameModal({ thread, onClose }: { thread: Thread; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const rename = useRenameThread(thread.id);
  const [title, setTitle] = useState(thread.title);
  return (
    <Modal
      open
      title={t("thread.rename")}
      okText={t("common.save")}
      cancelText={t("common.cancel")}
      confirmLoading={rename.isPending}
      onCancel={onClose}
      onOk={() =>
        rename.mutate(title.trim() || thread.title, {
          onSuccess: onClose,
          onError: (e) => message.error(errorText(e, t("thread.saveFailed"))),
        })
      }
    >
      <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} autoFocus />
    </Modal>
  );
}

export function ThreadHistory() {
  const router = useRouter();
  const pathname = usePathname();
  const { message, modal } = AntdApp.useApp();
  const del = useDeleteThread();
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    const open = () => {
      searchPending = false;
      setSearching(true);
    };
    if (searchPending) open();
    window.addEventListener(SEARCH_EVENT, open);
    return () => window.removeEventListener(SEARCH_EVENT, open);
  }, []);
  const [keyword, setKeyword] = useState("");
  const [origin, setOrigin] = useState<Origin>("direct");
  const [renaming, setRenaming] = useState<Thread>();
  const query = useDebounced(keyword.trim(), 300);
  const threadsQ = useThreads(undefined, { q: query, origin: origin === "all" ? undefined : origin });

  const visible = useMemo(() => threadsQ.data?.pages.flatMap((p) => p.data) ?? [], [threadsQ.data]);
  const groups = useMemo(() => groupThreads(visible), [visible]);

  const remove = (thread: Thread) =>
    modal.confirm({
      title: t("thread.confirmDelete"),
      content: t("history.deleteWarning"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () =>
        del.mutateAsync(thread.id).then(
          () => {
            if (pathname === `/chat/${thread.id}`) router.push("/");
          },
          (e: Error) => {
            message.error(errorText(e, t("thread.deleteFailed")));
          },
        ),
    });

  return (
    <div className={styles.hist}>
      <div className={styles.histHead}>
        <span>{ORIGINS[origin].title}</span>
        <span style={{ display: "inline-flex", gap: 2 }}>
          <Dropdown
            trigger={["click"]}
            menu={{
              selectable: true,
              selectedKeys: [origin],
              items: (Object.keys(ORIGINS) as Origin[]).map((k) => ({ key: k, label: ORIGINS[k].label })),
              onClick: ({ key }) => setOrigin(key as Origin),
            }}
          >
            <button type="button" className={styles.iconBtn} title={t("history.filter")} aria-label={t("history.filter")}>
              <Icon name="filter" size={14} />
            </button>
          </Dropdown>
          <button
            type="button"
            className={styles.iconBtn}
            title={t("history.search")}
            aria-label={t("history.search")}
            onClick={() => {
              setSearching((v) => !v);
              setKeyword("");
            }}
          >
            <Icon name={searching ? "x" : "search"} size={14} />
          </button>
        </span>
      </div>
      {searching && (
        <Input
          size="small"
          allowClear
          autoFocus
          placeholder={t("history.searchHint")}
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          style={{ margin: "2px 0 6px" }}
        />
      )}

      {threadsQ.isPending && <div className={styles.histGroup}>{t("common.loading")}</div>}
      {threadsQ.isLoadingError && (
        <div className={styles.histGroup} role="alert">
          <Rich>{t.rich("history.loadFailed", { error: errorText(threadsQ.error), a: (said) => <a onClick={() => void threadsQ.refetch()}>{said}</a> })}</Rich>
        </div>
      )}
      {threadsQ.isSuccess && visible.length === 0 && (
        <div className={styles.histGroup}>{query ? t("common.nothingFound") : t("history.empty")}</div>
      )}

      {groups.map(([label, list]) => (
        <div key={label}>
          <div className={styles.histGroup}>{label}</div>
          {list.map((one) => {
            const badge = threadBadge(one);
            const active = pathname === `/chat/${one.id}`;
            return (
              <Link
                key={one.id}
                href={`/chat/${one.id}`}
                className={styles.histItem}
                aria-current={active ? "page" : undefined}
                title={`${one.title} · ${one.agent_name}`}
              >
                {badge?.needsMe ? (
                  <span className={`${styles.dot} ${styles.dotWait}`} title={t("history.needsYou")} />
                ) : badge?.live ? (
                  <span className={`${styles.dot} ${styles.dotRun}`} title={t("common.inProgress")} />
                ) : null}
                <span
                  className={styles.histAvatar}
                  style={{ background: avatarBackground(one.agent_avatar_key, one.agent_id) }}
                  title={one.agent_name}
                >
                  {avatarLetter(one.agent_name)}
                </span>
                <span className={styles.histTitle}>{one.title || t("common.newChat")}</span>
                {one.source_app && <span className={styles.histTag}>{appName(one.source_app)}</span>}
                <span className={styles.histTime}>{relativeTime(one.updated_at)}</span>
                <Dropdown
                  trigger={["click"]}
                  menu={{
                    items: [
                      { key: "rename", icon: <Icon name="pencil" size={14} />, label: t("common.rename") },
                      { type: "divider" },
                      { key: "delete", icon: <Icon name="trash" size={14} />, label: t("common.delete"), danger: true },
                    ],
                    onClick: ({ key, domEvent }) => {
                      domEvent.preventDefault();
                      domEvent.stopPropagation();
                      if (key === "rename") setRenaming(one);
                      if (key === "delete") remove(one);
                    },
                  }}
                >
                  <button
                    type="button"
                    className={`${styles.iconBtn} ${styles.histMore}`}
                    aria-label={t("common.more")}
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                    }}
                  >
                    <Icon name="more" size={14} />
                  </button>
                </Dropdown>
              </Link>
            );
          })}
        </div>
      ))}

      {threadsQ.hasNextPage && (
        <button
          type="button"
          className={styles.item}
          style={{ justifyContent: "center", color: "var(--fg-3)", fontSize: 13 }}
          onClick={() => void threadsQ.fetchNextPage()}
          disabled={threadsQ.isFetchingNextPage}
        >
          {threadsQ.isFetchingNextPage ? t("common.loading") : t("history.loadMore")}
        </button>
      )}

      {renaming && <RenameModal thread={renaming} onClose={() => setRenaming(undefined)} />}
    </div>
  );
}
