"use client";

import type { RecordOut } from "@atlas/api-types/message";
import { CountFilter, DataTable, ListToolbar, LoadMore, PageHead, SearchInput, useDebounced } from "@atlas/ui";
import { Select, Tag } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { SourceFilters } from "@/components/bots";
import { Manager } from "@/components/Manager";
import { RecordDrawer } from "@/components/RecordDrawer";
import { RecordStatus } from "@/components/RecordStatus";
import { when } from "@/lib/format";
import { useBot, useRecords, useStatuses, type RecordRef } from "@/lib/hooks";

type Direction = "all" | "in" | "out";

function Records() {
  const router = useRouter();
  const bot = useSearchParams().get("bot") ?? undefined;
  const botName = useBot(bot ?? "").data?.name;
  const [text, setText] = useState("");
  const [direction, setDirection] = useState<Direction>("all");
  const [status, setStatus] = useState<RecordOut["status"]>();
  const [from, setFrom] = useState<{ system?: string; channel?: string }>({});
  const [shown, setShown] = useState<RecordRef | null>(null);
  const q = useDebounced(text, 300).trim();
  const statuses = useStatuses();
  const records = useRecords(
    { ...from, bot, status, direction: direction === "all" ? undefined : direction, q: q || undefined },
    50,
  );
  const rows = records.data?.pages.flatMap((p) => p.items);
  const filtered = !!(q || status || bot || from.system || from.channel || direction !== "all");

  return (
    <div className="ms-page ms-wide">
      <PageHead title="消息记录" sub="查询消息的收发状态与失败原因" />
      <ListToolbar>
        <SearchInput value={text} onChange={setText} placeholder="搜索用户、标题或机器人" width={220} />
        <CountFilter<Direction>
          value={direction}
          onChange={(v) => {
            setDirection(v);
            setStatus(undefined);
          }}
          options={[
            { value: "all", label: "全部" },
            { value: "in", label: "接收" },
            { value: "out", label: "发送" },
          ]}
        />
        <SourceFilters {...from} onChange={setFrom} />
        <Select
          allowClear
          aria-label="状态"
          placeholder="全部状态"
          style={{ width: 140 }}
          value={status}
          options={statuses.data
            ?.filter((s) => direction === "all" || s.direction === direction)
            .map((s) => ({ value: s.code, label: s.name }))}
          onChange={setStatus}
        />
        {bot && (
          <Tag closable onClose={() => router.replace("/records")}>
            机器人：{botName ?? "…"}
          </Tag>
        )}
      </ListToolbar>
      <DataTable<RecordOut>
        rowKey={(r) => `${r.direction}.${r.id}`}
        dataSource={rows}
        loading={records.isLoading}
        error={records.error}
        onRetry={() => void records.refetch()}
        onOpen={(r) => setShown({ direction: r.direction, id: r.id })}
        empty={filtered ? "没有符合条件的消息" : "暂无消息记录"}
        columns={[
          { title: "时间", dataIndex: "at", width: 170, render: when },
          { title: "方向", dataIndex: "direction", width: 70, render: (v: string) => (v === "in" ? "接收" : "发送") },
          { title: "消息内容", dataIndex: "title", minWidth: 200 },
          { title: "用户 / 群", width: 130, render: (_, r) => (r.people > 1 ? `${r.who} 等 ${r.people} 人` : r.who) },
          { title: "机器人", width: 140, render: (_, r) => r.bot_name ?? <span className="ms-muted">已删除的机器人</span> },
          { title: "渠道", dataIndex: "channel_name", width: 90, render: (v) => v ?? "—" },
          { title: "所属系统", dataIndex: "system_name", width: 120, render: (v) => v ?? "—" },
          { title: "状态", width: 120, render: (_, r) => <RecordStatus record={r} /> },
        ]}
      />
      <LoadMore query={records} />
      <RecordDrawer at={shown} onClose={() => setShown(null)} />
    </div>
  );
}

export default function RecordsPage() {
  return (
    <Manager>
      <Records />
    </Manager>
  );
}
