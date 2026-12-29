"use client";

import {
  CountFilter,
  DataTable,
  date,
  errorText,
  Icon,
  ListToolbar,
  PAGE_SIZE,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { Alert, App as AntdApp, Button, Select, Skeleton, Space, Switch, Tabs, Tag, Tooltip, Typography } from "antd";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  type EntryQuery,
  SOURCE_LABEL,
  sourceLabel,
  isMemoryDisabled,
  memoryApi,
  useMemoryEntries,
  useMemoryMutation,
  useMemorySettings,
  useMemoryTopics,
  useSourceThreads,
} from "@/api/memories";
import type { MemoryEntry, MemoryTopic } from "@/api/types";

import { BackfillNotice } from "./BackfillNotice";
import { AddEntryModal, CorrectEntryModal, MoveEntriesModal, TopicEditModal } from "./dialogs";
import { EntryHistoryDrawer } from "./EntryHistoryDrawer";
import { RevisionsTab } from "./RevisionsTab";

type EntryStatus = NonNullable<EntryQuery["status"]>;
const SOURCE_COLOR: Record<string, string> = { user: "blue", agent: "purple", backfill: "gold" };

export function MemoryPage() {
  const { message, modal } = AntdApp.useApp();
  const topicsQ = useMemoryTopics();
  const settingsQ = useMemorySettings();
  const [topic, setTopic] = useState<string | null>(null);
  const [tab, setTab] = useState("entries");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<MemoryTopic | null>(null);
  const [history, setHistory] = useState<number | null>(null);
  const setPaused = useMemoryMutation(memoryApi.setPaused);
  const purgeAll = useMemoryMutation(memoryApi.purgeAll);
  const deleteTopic = useMemoryMutation(memoryApi.deleteTopic);

  const disabled = isMemoryDisabled(topicsQ.error);
  const topics = topicsQ.data?.data ?? [];
  const limit = topicsQ.data?.topic_max_chars ?? 0;
  const current = topics.find((t) => t.code === topic) ?? null;

  useEffect(() => {
    if (topic && topicsQ.data && !current) setTopic(null);
  }, [topic, topicsQ.data, current]);

  const paused = settingsQ.data?.paused ?? false;

  const confirmPurge = () =>
    modal.confirm({
      title: t("memory.confirmClearAll"),
      content: t("memory.clearAllWarning"),
      okText: t("memory.clearAllOk"),
      okButtonProps: { danger: true },
      onOk: () =>
        purgeAll.mutateAsync(undefined).then(
          () => message.success(t("memory.clearedAll")),
          (e: Error) => message.error(errorText(e)),
        ),
    });
  const confirmDeleteTopic = (memoryTopic: MemoryTopic) =>
    modal.confirm({
      title: t("memory.confirmDeleteTopic", { code: memoryTopic.code }),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: () =>
        deleteTopic.mutateAsync(memoryTopic.code).then(
          () => message.success(t("memory.topicDeleted")),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <>
      {!disabled && (
        <Space size={12} style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
          <Tooltip title={t("memory.allowHint")}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
              {t("memory.allow")}
              <Switch
                size="small"
                checked={!paused}
                loading={setPaused.isPending}
                disabled={!settingsQ.data}
                onChange={(on) =>
                  setPaused
                    .mutateAsync(!on)
                    .then(() => message.success(on ? t("memory.resumed") : t("memory.paused")))
                    .catch((e: Error) => message.error(errorText(e)))
                }
              />
            </span>
          </Tooltip>
          <Button icon={<Icon name="plus" size={14} />} onClick={() => setAdding(true)} disabled={!topicsQ.data}>
            {t("common.add")}
          </Button>
        </Space>
      )}
      {disabled && (
        <Alert
          type="info"
          showIcon
          message={t("memory.notConnected")}
          description={t("memory.notConnectedHint")}
        />
      )}
      {topicsQ.error && !disabled && (
        <Alert type="error" showIcon message={t("common.loadFailed")} description={errorText(topicsQ.error)} />
      )}
      {topicsQ.isPending && <Skeleton active paragraph={{ rows: 6 }} />}
      {paused && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={t("memory.pausedNote")}
        />
      )}
      {topicsQ.data && <BackfillNotice />}
      {topicsQ.data && (
        <div style={{ display: "grid", gridTemplateColumns: "240px minmax(0, 1fr)", gap: 24 }}>
          <TopicList topics={topics} limit={limit} selected={topic} onSelect={setTopic} />
          <div style={{ minWidth: 0 }}>
            {current && (
              <TopicHeader
                topic={current}
                limit={limit}
                onEdit={() => setEditing(current)}
                onDelete={() => confirmDeleteTopic(current)}
              />
            )}
            <Tabs
              activeKey={tab}
              onChange={setTab}
              items={[
                {
                  key: "entries",
                  label: t("memory.entries"),
                  children: <EntriesPanel topics={topics} topic={topic} onOpenEntry={setHistory} />,
                },
                {
                  key: "revisions",
                  label: t("memory.revisions"),
                  children: tab === "revisions" ? <RevisionsTab onOpenEntry={setHistory} /> : null,
                },
              ]}
            />
          </div>
        </div>
      )}
      {!disabled && topics.length > 0 && (
        <div style={{ display: "flex", justifyContent: "flex-end", marginTop: 24 }}>
          <Button danger type="text" onClick={confirmPurge}>
            {t("memory.clearAll")}
          </Button>
        </div>
      )}

      <AddEntryModal open={adding} topics={topics} defaultTopic={topic} onClose={() => setAdding(false)} />
      <TopicEditModal topic={editing} onClose={() => setEditing(null)} />
      <EntryHistoryDrawer number={history} onClose={() => setHistory(null)} />
    </>
  );
}

function TopicList({
  topics,
  limit,
  selected,
  onSelect,
}: {
  topics: MemoryTopic[];
  limit: number;
  selected: string | null;
  onSelect: (code: string | null) => void;
}) {
  const total = topics.reduce((n, t) => n + t.entry_count, 0);
  const item = (key: string | null, title: React.ReactNode, meta: React.ReactNode) => {
    const active = selected === key;
    return (
      <button
        key={key ?? "__all__"}
        type="button"
        onClick={() => onSelect(key)}
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 2,
          padding: "8px 10px",
          textAlign: "left",
          border: `1px solid ${active ? "var(--line)" : "transparent"}`,
          borderRadius: 8,
          background: active ? "var(--bg-2)" : "transparent",
          color: "inherit",
          cursor: "pointer",
        }}
      >
        <span style={{ fontWeight: 600, fontSize: 13, display: "flex", alignItems: "center", gap: 6 }}>{title}</span>
        <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{meta}</span>
      </button>
    );
  };
  return (
    <nav aria-label={t("memory.topics")} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
      {item(null, t("memory.allTopics"), t("memory.topicSummary", { count: topics.length, total }))}
      {topics.map((topic) =>
        item(
          topic.code,
          <>
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{topic.code}</span>
            {topic.resident && (
              <Tag color="cyan" style={{ margin: 0 }}>
                {t("memory.resident")}
              </Tag>
            )}
          </>,
          <>
            {t("memory.topicSize", { entries: topic.entry_count, chars: topic.char_count })}
            {topic.over_limit && limit > 0 && <span style={{ color: "var(--warning)" }}> {t("memory.overLimitMark")}</span>}
          </>,
        ),
      )}
      {!topics.length && (
        <Typography.Text type="secondary" style={{ fontSize: 12, padding: "8px 10px" }}>
          {t("memory.noTopics")}
        </Typography.Text>
      )}
    </nav>
  );
}

function TopicHeader({
  topic,
  limit,
  onEdit,
  onDelete,
}: {
  topic: MemoryTopic;
  limit: number;
  onEdit: () => void;
  onDelete: () => void;
}) {
  return (
    <div style={{ display: "flex", alignItems: "flex-start", gap: 12, marginBottom: 4 }}>
      <div style={{ minWidth: 0, flex: 1 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            {topic.code}
          </Typography.Title>
          <Tag color={topic.resident ? "cyan" : "default"}>{topic.resident ? t("memory.resident") : t("memory.onDemand")}</Tag>
          {topic.over_limit && (
            <Tooltip title={t("memory.overLimitHint", { limit })}>
              <Tag color="warning">{t("memory.overLimit")}</Tag>
            </Tooltip>
          )}
        </div>
        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
          {topic.description || t("memory.noNotes")}
        </Typography.Text>
      </div>
      <RowActions
        items={[
          { key: "edit", label: t("memory.editTopic"), primary: true, onClick: onEdit },
          {
            key: "delete",
            label: t("memory.deleteTopic"),
            danger: true,
            disabled: topic.entry_count > 0,
            hint: topic.entry_count > 0 ? t("memory.topicNotEmpty") : undefined,
            onClick: onDelete,
          },
        ]}
      />
    </div>
  );
}

function originThread(e: MemoryEntry): string | undefined {
  const thread = e.origin?.thread;
  return typeof thread === "string" ? thread : undefined;
}

function EntriesPanel({
  topics,
  topic,
  onOpenEntry,
}: {
  topics: MemoryTopic[];
  topic: string | null;
  onOpenEntry: (n: number) => void;
}) {
  const { message, modal } = AntdApp.useApp();
  const [status, setStatus] = useState<EntryStatus>("active");
  const [source, setSource] = useState<string>();
  const [keyword, setKeyword] = useState("");
  const [selected, setSelected] = useState<number[]>([]);
  const [correcting, setCorrecting] = useState<MemoryEntry | null>(null);
  const [moving, setMoving] = useState<number[] | null>(null);
  const restore = useMemoryMutation((n: number) => memoryApi.restoreEntry(n));
  const purge = useMemoryMutation(memoryApi.purgeEntry);

  const query = {
    status,
    topic: topic ?? undefined,
    source,
    q: useDebounced(keyword.trim(), 300) || undefined,
  };
  const scope = JSON.stringify(query);
  const { page, pagination } = usePaging(scope);
  useEffect(() => setSelected([]), [scope]);

  const entriesQ = useMemoryEntries({ ...query, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
  const rows = entriesQ.data?.data ?? [];
  const threadIds = useMemo(
    () => [...new Set(rows.map(originThread).filter((t): t is string => !!t))],
    [rows],
  );
  const threadsQ = useSourceThreads(threadIds);

  function act(p: Promise<unknown>, ok: string) {
    return p.then(() => message.success(ok)).catch((e: Error) => message.error(errorText(e)));
  }
  const confirmPurge = (e: MemoryEntry) =>
    modal.confirm({
      title: t("memory.confirmPurge", { number: e.number }),
      content: t("memory.purgeWarning"),
      okText: t("memory.purge"),
      okButtonProps: { danger: true },
      onOk: () => act(purge.mutateAsync(e.number), t("memory.purged")),
    });

  return (
    <>
      <div style={{ marginBottom: 12 }}>
        <ListToolbar
          extra={
            selected.length > 0 &&
            status === "active" && (
              <Button onClick={() => setMoving(selected)}>{t("memory.moveSelected", { count: selected.length })}</Button>
            )
          }
        >
          <SearchInput placeholder={t("memory.search")} value={keyword} onChange={setKeyword} />
          <CountFilter
            value={status}
            onChange={setStatus}
            options={[
              { value: "active", label: t("memory.active") },
              { value: "deleted", label: t("common.deleted") },
              { value: "all", label: t("common.all") },
            ]}
          />
          <Select
            allowClear
            placeholder={t("memory.allSources")}
            style={{ width: 140 }}
            value={source}
            onChange={setSource}
            options={Object.entries(SOURCE_LABEL).map(([value, label]) => ({ value, label }))}
          />
        </ListToolbar>
      </div>
      <DataTable<MemoryEntry>
        rowKey="number"
        loading={entriesQ.isPending}
        error={entriesQ.error}
        onRetry={() => void entriesQ.refetch()}
        dataSource={rows}
        empty={
          query.q || source
            ? t("memory.noMatch")
            : status === "deleted"
              ? t("memory.noDeleted")
              : t("memory.empty")
        }
        rowSelection={
          status === "active"
            ? { selectedRowKeys: selected, onChange: (keys) => setSelected(keys as number[]) }
            : undefined
        }
        pagination={pagination(entriesQ.data?.total)}
        columns={[
          {
            title: t("common.content"),
            render: (_, e) => (
              <span style={{ lineHeight: 1.6, opacity: e.status === "active" ? 1 : 0.65 }}>
                {e.content}
                <span style={{ color: "var(--fg-3)", fontFamily: "var(--mono)", fontSize: 12, marginLeft: 6 }}>
                  #{e.number}
                </span>
                {e.status !== "active" && (
                  <Tag style={{ marginLeft: 6 }}>{e.superseded_by ? t("memory.replacedBy", { number: e.superseded_by }) : t("memory.forgotten")}</Tag>
                )}
              </span>
            ),
          },
          ...(topic
            ? []
            : [{ title: t("memory.topic"), width: 130, render: (_: unknown, e: MemoryEntry) => e.topic ?? "—" }]),
          {
            title: t("common.source"),
            width: 190,
            render: (_, e) => {
              const id = originThread(e);
              const one = id ? threadsQ.data?.get(id) : undefined;
              const gone = !one && threadsQ.isSuccess && !threadsQ.isPlaceholderData;
              return (
                <div style={{ display: "flex", flexDirection: "column", gap: 2, alignItems: "flex-start" }}>
                  <Tag color={e.source ? SOURCE_COLOR[e.source] : undefined}>{sourceLabel(e.source)}</Tag>
                  {id &&
                    (gone ? (
                      <span style={{ color: "var(--fg-3)", fontSize: 12 }}>{t("memory.chatDeleted")}</span>
                    ) : (
                      <Link href={`/chat/${one?.parent_thread_id ?? id}`} style={{ fontSize: 12 }}>
                        {one?.title || t("memory.unnamedChat")}
                      </Link>
                    ))}
                </div>
              );
            },
          },
          {
            title: t("memory.recordedAt"),
            width: 100,
            render: (_, e) => <span style={{ color: "var(--fg-2)", fontSize: 12 }}>{date(e.occurred_at)}</span>,
          },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, e) => (
              <RowActions
                items={[
                  e.status === "active"
                    ? { key: "correct", label: t("memory.correct"), primary: true, onClick: () => setCorrecting(e) }
                    : {
                        key: "restore",
                        label: t("memoryOp.restore"),
                        primary: true,
                        loading: restore.isPending && restore.variables === e.number,
                        onClick: () => void act(restore.mutateAsync(e.number), t("memory.restored", { number: e.number })),
                      },
                  { key: "history", label: t("memory.history"), onClick: () => onOpenEntry(e.number) },
                  e.status === "active" && { key: "move", label: t("memory.moveTo"), onClick: () => setMoving([e.number]) },
                  { key: "purge", label: t("memory.purge"), danger: true, onClick: () => confirmPurge(e) },
                ]}
              />
            ),
          },
        ]}
      />
      <CorrectEntryModal entry={correcting} topics={topics} onClose={() => setCorrecting(null)} />
      <MoveEntriesModal
        numbers={moving}
        topics={topics}
        onClose={() => {
          setMoving(null);
          setSelected([]);
        }}
      />
    </>
  );
}
