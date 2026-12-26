"use client";

import { DataTable, ListToolbar, PAGE_SIZE, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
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
  const { enable, disable } = useSwitchBot();
  const filtered = !!q || !!from.system || !!from.channel;

  return (
    <div className="ms-page">
      <PageHead title="机器人" sub="统一管理各接入系统创建的机器人，创建和删除在所属系统中操作" />
      <ListToolbar>
        <SearchInput value={text} onChange={setText} placeholder="搜索机器人名称" />
        <SourceFilters {...from} onChange={setFrom} />
      </ListToolbar>
      <DataTable
        rowKey="id"
        dataSource={bots.data?.items}
        loading={bots.isLoading}
        error={bots.error}
        onRetry={() => void bots.refetch()}
        onOpen={(b) => router.push(`/bots/${b.id}`)}
        pagination={paging.pagination(bots.data?.total)}
        empty={filtered ? "没有符合条件的机器人" : "暂无机器人，请在接入系统中创建，例如智能体的编辑页"}
        columns={[
          { title: "机器人名称", dataIndex: "name", render: (v: string) => <b>{v}</b> },
          { title: "所属系统", dataIndex: "system_name", width: 130 },
          { title: "渠道", dataIndex: "channel_name", width: 100 },
          {
            title: "状态",
            width: 200,
            render: (_, b) => (
              <>
                <BotStatus bot={b} />
                {b.reason && <div className="ms-muted ms-xs">{b.reason}</div>}
              </>
            ),
          },
          { title: "创建人", dataIndex: "created_by", width: 110 },
          { title: "最近收到消息", dataIndex: "last_in_at", width: 180, render: when },
          {
            title: "操作",
            width: 80,
            render: (_, b) => (
              <RowActions
                items={[
                  b.status === "ready"
                    ? { key: "disable", label: "停用", danger: true, onClick: () => disable(b) }
                    : { key: "enable", label: "启用", onClick: () => void enable(b) },
                ]}
              />
            ),
          },
        ]}
      />
    </div>
  );
}

export default function BotsPage() {
  return (
    <Manager>
      <Bots />
    </Manager>
  );
}
