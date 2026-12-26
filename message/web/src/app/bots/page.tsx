"use client";

import type { BotRowOut } from "@atlas/api-types/message";
import { DataTable, ListToolbar, NameCell, PAGE_SIZE, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { BotStatus, SourceFilters, useSwitchBot } from "@/components/bots";
import { Manager } from "@/components/Manager";
import { when } from "@/lib/format";
import { useBots } from "@/lib/hooks";

function Bots() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [from, setFrom] = useState<{ system?: string; channel?: string }>({});
  const q = useDebounced(text, 300).trim();
  const paging = usePaging(JSON.stringify([q, from]));
  const bots = useBots(paging.page, PAGE_SIZE, { ...from, q: q || undefined });
  const switching = useSwitchBot();
  const filtered = !!q || !!from.system || !!from.channel;

  return (
    <>
      <PageHead title="机器人" />
      <ListToolbar>
        <SearchInput value={text} onChange={setText} placeholder="搜索机器人名称" />
        <SourceFilters {...from} onChange={setFrom} />
      </ListToolbar>
      <DataTable<BotRowOut>
        rowKey="id"
        dataSource={bots.data?.items}
        loading={bots.isLoading}
        error={bots.error}
        onRetry={() => void bots.refetch()}
        onOpen={(b) => router.push(`/bots/${b.id}`)}
        pagination={paging.pagination(bots.data?.total)}
        empty={filtered ? "没有符合条件的机器人" : "暂无机器人，可在智能体编辑页或监控告警的通知渠道中添加"}
        columns={[
          { title: "机器人", minWidth: 180, render: (_, b) => <NameCell name={b.name} sub={b.channel_name} /> },
          { title: "所属应用", width: 140, dataIndex: "system_name" },
          {
            title: "状态",
            width: 200,
            render: (_, b) => (
              <>
                <BotStatus bot={b} />
                {b.reason && <div className="ms-sub">{b.reason}</div>}
              </>
            ),
          },
          { title: "创建人", width: 120, dataIndex: "created_by" },
          { title: "最近收到消息", width: 180, dataIndex: "last_in_at", render: when },
          {
            title: "操作",
            width: 120,
            render: (_, b) => (
              <RowActions
                items={[
                  { key: "records", label: "消息记录", primary: true, onClick: () => router.push(`/records?bot=${b.id}`) },
                  { key: "matches", label: "账号匹配", onClick: () => router.push(`/matches?bot=${b.id}`) },
                  switching.item(b),
                ]}
              />
            ),
          },
        ]}
      />
    </>
  );
}

export default function BotsPage() {
  return (
    <Manager>
      <Bots />
    </Manager>
  );
}
