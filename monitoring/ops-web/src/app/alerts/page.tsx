"use client";

/**
 * 监控告警 · 告警：现在哪些在触发、以前触发过哪些、消息发给了谁。
 */
import { dateTime, OBSERVER_TIP, opsUrl } from "@atlas/ops-ui";
import { DataTable, EmptyState, ErrorBox, ListToolbar, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Card, Segmented, Select, Skeleton, Tag, Tooltip } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { SilenceModal } from "@/components/SilenceModal";
import { LEVEL, LevelTag, MESSAGE_STATUS, MessageTag } from "@/components/tags";
import { useAct, useAlerts, useHistory, useMessages, useMonitoring, type AlertGroup, type AlertObject, type Message, type MessageStatus, type PastAlert } from "@/lib/monitoring";

const TABS = [
  { value: "now", label: "正在触发" },
  { value: "past", label: "历史" },
  { value: "messages", label: "通知记录" },
] as const;
type Tab = (typeof TABS)[number]["value"];

/** useSearchParams 要包在 Suspense 里 */
export default function Page() {
  return (
    <Suspense>
      <AlertsPage />
    </Suspense>
  );
}

function AlertsPage() {
  const router = useRouter();
  const given = useSearchParams().get("tab");
  const tab: Tab = TABS.find((t) => t.value === given)?.value ?? "now";
  return (
    <>
      <PageHead title="告警" sub="业务告警按配置里的路由通知；基础告警（平台自己坏没坏）直接发到运维群" />
      <ListToolbar>
        <Segmented<Tab> value={tab} onChange={(t) => router.replace(`/alerts?tab=${t}`)} options={[...TABS]} />
      </ListToolbar>
      {tab === "now" ? <Current /> : tab === "past" ? <Past /> : <Messages />}
    </>
  );
}

function Current() {
  const q = useAlerts();
  if (q.isLoading) return <Skeleton active />;
  return (
    <>
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      {q.data?.data.map((g) => <Group key={`${g.kind}:${g.config_uuid ?? g.name}`} group={g} />)}
      {q.data?.total === 0 && <EmptyState>没有正在触发的告警</EmptyState>}
    </>
  );
}

function Group({ group }: { group: AlertGroup }) {
  const { writable } = useMonitoring();
  const act = useAct();
  const [silencing, setSilencing] = useState<AlertObject[] | null>(null);
  const base = group.kind === "base";
  const loud = group.objects.filter((o) => !o.silence);
  return (
    <Card
      size="small"
      style={{ marginBottom: 16 }}
      title={
        <span className="ops-row" style={{ flexWrap: "wrap" }}>
          {group.name}
          <Tag>{base ? "基础告警" : "业务告警"}</Tag>
          <LevelTag level={group.level} />
          {loud.length === 0 && <Tag>已静默</Tag>}
        </span>
      }
      extra={
        <span className="ops-row">
          {base && group.service && <a href={opsUrl("logquery", `/search?service=${encodeURIComponent(group.service)}`)}>看日志</a>}
          {loud.length > 0 && (
            <Button size="small" disabled={!writable} title={writable ? undefined : OBSERVER_TIP} onClick={() => setSilencing(loud)}>
              {group.objects.length > 1 ? "全部静默" : "静默"}
            </Button>
          )}
        </span>
      }
    >
      <div className="ops-muted" style={{ marginBottom: 10 }}>
        {base ? group.summary : `触发条件：${group.conditions.join("；")}`}
      </div>
      <DataTable<AlertObject>
        inset
        rowKey="alert_uuid"
        dataSource={group.objects}
        columns={[
          {
            title: "对象",
            render: (_, o) => (
              <>
                {o.name}
                {o.silence && (
                  <Tooltip title={`${o.silence.by}：${o.silence.reason}`}>
                    <Tag style={{ marginLeft: 8 }}>静默到 {dateTime(o.silence.until)}</Tag>
                  </Tooltip>
                )}
              </>
            ),
          },
          ...(base
            ? []
            : [
                { title: "规则", width: 140, render: (_: unknown, o: AlertObject) => o.rule },
                { title: "最近的数", render: (_: unknown, o: AlertObject) => o.values.join("，") || "—" },
                { title: "通知过", render: (_: unknown, o: AlertObject) => <Told object={o} /> },
              ]),
          { title: "开始", width: 170, render: (_, o) => <span className="ops-muted ops-nw">{dateTime(o.started_at)}</span> },
          {
            width: 90,
            render: (_, o) =>
              writable && (
                <RowActions
                  items={[
                    o.silence
                      ? {
                          key: "unsilence",
                          label: "取消静默",
                          primary: true,
                          onClick: () => void act((api) => api.post("/monitoring/alerts/unsilence", { alert_uuids: [o.alert_uuid] }), "已取消静默"),
                        }
                      : group.objects.length > 1 && { key: "silence", label: "静默", primary: true, onClick: () => setSilencing([o]) },
                  ]}
                />
              ),
          },
        ]}
      />
      {silencing && <SilenceModal title={group.name} ids={silencing.map((o) => o.alert_uuid)} onClose={() => setSilencing(null)} />}
    </Card>
  );
}

function Told({ object }: { object: AlertObject }) {
  if (!object.told.length) return <span className="ops-muted">还没有</span>;
  return (
    <>
      {object.told.map((t) => (
        <div key={`${t.channel}:${t.level}`} className="ops-nw">
          {t.channel}（{LEVEL[t.level]}）<span className="ops-sub">{dateTime(t.at)}</span>
          {t.status !== "sent" && <> <MessageTag status={t.status} /></>}
        </div>
      ))}
    </>
  );
}

const DAYS = [1, 7, 30, 180].map((d) => ({ value: d, label: `最近 ${d} 天` }));

function Past() {
  const [search, setSearch] = useState("");
  const [days, setDays] = useState(7);
  const text = useDebounced(search, 300);
  const paging = usePaging(`${text}|${days}`);
  const q = useHistory(text, days, paging.page);
  return (
    <>
      <ListToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="搜告警的名称" />
        <Select value={days} onChange={setDays} options={DAYS} style={{ width: 130 }} />
      </ListToolbar>
      <DataTable<PastAlert>
        rowKey="alert_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="这段时间没有触发过、又恢复了的告警"
        columns={[
          {
            title: "告警",
            render: (_, a) => (
              <>
                {a.title}
                <div className="ops-sub">{a.kind === "base" ? "基础告警" : a.rule}</div>
              </>
            ),
          },
          { title: "对象", render: (_, a) => a.name },
          { title: "最后的数", render: (_, a) => a.values.join("，") || "—" },
          { title: "开始", width: 170, render: (_, a) => <span className="ops-nw">{dateTime(a.started_at)}</span> },
          { title: "恢复", width: 170, render: (_, a) => <span className="ops-nw">{dateTime(a.ended_at)}</span> },
        ]}
      />
    </>
  );
}

function Messages() {
  const { writable } = useMonitoring();
  const act = useAct();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<MessageStatus[]>([]);
  const text = useDebounced(search, 300);
  const paging = usePaging(`${text}|${status.join()}`);
  const q = useMessages(text, status, paging.page);
  return (
    <>
      <ListToolbar>
        <SearchInput value={search} onChange={setSearch} placeholder="搜标题" />
        <Select mode="multiple" allowClear value={status} onChange={setStatus} options={MESSAGE_STATUS} placeholder="全部状态" style={{ minWidth: 160 }} />
      </ListToolbar>
      <DataTable<Message>
        rowKey="message_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={paging.pagination(q.data?.total)}
        empty="没有发过通知。基础告警不在这里：它们由 Alertmanager 直接发"
        expandable={{ expandedRowRender: (m) => <div style={{ whiteSpace: "pre-wrap" }}>{m.body}</div> }}
        columns={[
          { title: "标题", dataIndex: "title" },
          { title: "发给", width: 160, dataIndex: "channel" },
          { title: "对象", width: 80, dataIndex: "objects" },
          {
            title: "状态",
            render: (_, m) => (
              <>
                <MessageTag status={m.status} />
                {m.error && (
                  <div className="ops-sub">
                    {m.error}
                    {m.attempts > 1 && `（试了 ${m.attempts} 次）`}
                  </div>
                )}
              </>
            ),
          },
          { title: "时间", width: 170, render: (_, m) => <span className="ops-muted ops-nw">{dateTime(m.sent_at ?? m.created_at)}</span> },
          {
            width: 90,
            render: (_, m) =>
              writable &&
              m.status === "failed" && (
                <RowActions
                  items={[{ key: "retry", label: "重发", primary: true, onClick: () => void act((api) => api.post(`/monitoring/messages/${m.message_uuid}/retry`), "已经排上，马上再发") }]}
                />
              ),
          },
        ]}
      />
    </>
  );
}
