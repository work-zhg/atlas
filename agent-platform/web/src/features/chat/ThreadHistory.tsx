"use client";

/**
 * 智能平台左侧的「最近对话」（同 ChatGPT / Claude）：取代原来单独的一栏会话列表，对话区更宽。
 *
 * ★ 进行中 / 等你确认的会话标一个圆点：用户离开后要能一眼找回需要处理的那条。
 * ★ 搜索走后端：标题、智能体名、对话内容都能搜，不受已加载的条数限制（产品走查 2026-12-17 #2）。
 * ★ 默认只列自己发起的；业务应用（TeamFlow 等）建的对话在那边继续，这里收进筛选。
 */
import { App as AntdApp, Dropdown, Input, Modal } from "antd";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useDeleteThread, useRenameThread, useThreads } from "@/api/threads";
import type { Thread } from "@/api/types";
import { Icon } from "@/components/Icon";
import styles from "@/components/shell/shell.module.css";
import { avatarBackground, avatarLetter } from "@/features/agents/avatar";
import { relativeTime } from "@/lib/format";
import { appName, threadBadge } from "./threadState";

const DAY = 86_400_000;

/**
 * 快捷键 ⌘/Ctrl + K 打开搜索。侧栏可能还没挂上（刚从别的平台跳回首页）：先记下，挂上时照样打开。
 */
let searchPending = false;
const SEARCH_EVENT = "atlas:search-threads";
export function openThreadSearch(): void {
  searchPending = true;
  window.dispatchEvent(new Event(SEARCH_EVENT));
}

type Origin = "direct" | "app" | "all";
const ORIGINS: Record<Origin, { title: string; label: string }> = {
  direct: { title: "最近对话", label: "我发起的对话" },
  app: { title: "来自业务应用", label: "来自业务应用（TeamFlow 等）" },
  all: { title: "全部对话", label: "全部对话" },
};

/** 打字停下来再查：每敲一个字就查一次后端没必要 */
function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

function groupThreads(threads: Thread[]): [string, Thread[]][] {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const buckets: Record<string, Thread[]> = { 今天: [], 昨天: [], "近 7 天": [], 更早: [] };
  for (const t of threads) {
    const ts = new Date(t.updated_at).getTime();
    const key = ts >= today ? "今天" : ts >= today - DAY ? "昨天" : ts >= today - 6 * DAY ? "近 7 天" : "更早";
    buckets[key]!.push(t);
  }
  return Object.entries(buckets).filter(([, list]) => list.length > 0);
}

function RenameModal({ thread, onClose }: { thread: Thread; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const rename = useRenameThread(thread.id);
  const [title, setTitle] = useState(thread.title);
  return (
    <Modal
      open
      title="重命名对话"
      okText="保存"
      cancelText="取消"
      confirmLoading={rename.isPending}
      onCancel={onClose}
      onOk={() =>
        rename.mutate(title.trim() || thread.title, {
          onSuccess: onClose,
          onError: (e) => message.error(`没有保存成功：${e.message}`),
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

  const remove = (t: Thread) =>
    modal.confirm({
      title: "删除这个对话？",
      content: "对话记录和它的文件会一起删除，不能恢复。",
      okText: "删除",
      okButtonProps: { danger: true },
      cancelText: "取消",
      onOk: () =>
        del.mutateAsync(t.id).then(
          () => {
            if (pathname === `/chat/${t.id}`) router.push("/");
          },
          (e: Error) => {
            message.error(`没有删除成功：${e.message}`);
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
            <button type="button" className={styles.iconBtn} title="筛选对话" aria-label="筛选对话">
              <Icon name="filter" size={14} />
            </button>
          </Dropdown>
          <button
            type="button"
            className={styles.iconBtn}
            title="搜索对话"
            aria-label="搜索对话"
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
          placeholder="搜标题、智能体或聊过的内容（⌘K）"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          style={{ margin: "2px 0 6px" }}
        />
      )}

      {threadsQ.isPending && <div className={styles.histGroup}>加载中…</div>}
      {!threadsQ.isPending && visible.length === 0 && (
        <div className={styles.histGroup}>{query ? "没有找到" : "还没有对话"}</div>
      )}

      {groups.map(([label, list]) => (
        <div key={label}>
          <div className={styles.histGroup}>{label}</div>
          {list.map((t) => {
            const badge = threadBadge(t);
            const active = pathname === `/chat/${t.id}`;
            return (
              <Link
                key={t.id}
                href={`/chat/${t.id}`}
                className={styles.histItem}
                aria-current={active ? "page" : undefined}
                title={`${t.title} · ${t.agent_name}`}
              >
                {badge?.needsMe ? (
                  <span className={`${styles.dot} ${styles.dotWait}`} title="等你确认" />
                ) : badge?.live ? (
                  <span className={`${styles.dot} ${styles.dotRun}`} title="进行中" />
                ) : null}
                <span
                  className={styles.histAvatar}
                  style={{ background: avatarBackground(t.agent_avatar_key, t.agent_id) }}
                  title={t.agent_name}
                >
                  {avatarLetter(t.agent_name)}
                </span>
                <span className={styles.histTitle}>{t.title || "新对话"}</span>
                {t.source_app && <span className={styles.histTag}>{appName(t.source_app)}</span>}
                <span className={styles.histTime}>{relativeTime(t.updated_at)}</span>
                <Dropdown
                  trigger={["click"]}
                  menu={{
                    items: [
                      { key: "rename", icon: <Icon name="pencil" size={14} />, label: "重命名" },
                      { type: "divider" },
                      { key: "delete", icon: <Icon name="trash" size={14} />, label: "删除", danger: true },
                    ],
                    onClick: ({ key, domEvent }) => {
                      domEvent.preventDefault();
                      domEvent.stopPropagation();
                      if (key === "rename") setRenaming(t);
                      if (key === "delete") remove(t);
                    },
                  }}
                >
                  <button
                    type="button"
                    className={`${styles.iconBtn} ${styles.histMore}`}
                    aria-label="更多"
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
          {threadsQ.isFetchingNextPage ? "加载中…" : "加载更多"}
        </button>
      )}

      {renaming && <RenameModal thread={renaming} onClose={() => setRenaming(undefined)} />}
    </div>
  );
}
