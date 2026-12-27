"use client";

import type { MatchOut } from "@atlas/api-types/message";
import {
  CountFilter,
  DataTable,
  errorText,
  ListToolbar,
  NameCell,
  PageHead,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Select, Tag } from "antd";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Manager } from "@/components/Manager";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useBot, useBots, useMatches } from "@/lib/hooks";

type Show = "all" | "matched" | "unmatched";

const SIZE = 20;
const STATE = {
  verified: <Tag color="success">本人已验证</Tag>,
  matched: <Tag color="success">已匹配</Tag>,
  unmatched: <Tag color="warning">未匹配</Tag>,
  pending: <Tag>待匹配</Tag>,
};

function Matches() {
  const params = useSearchParams();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const [picked, setPicked] = useState(params.get("bot") ?? undefined);
  const [show, setShow] = useState<Show>(params.get("show") === "unmatched" ? "unmatched" : "all");
  const [busy, setBusy] = useState<string | null>(null);
  const q = useDebounced(text, 300).trim();
  const bots = useBots(1, SIZE, { kind: "app", q: useDebounced(name, 300).trim() || undefined });
  const bot = picked ?? bots.data?.items[0]?.id;
  const chosen = useBot(bot ?? "").data;
  const paging = usePaging(JSON.stringify([bot, show, q]));
  const matches = useMatches(bot, show, q, paging.page, SIZE);
  const rows = matches.data?.items;

  const again = async (uids: string[], mark: string) => {
    if (!bot) return;
    setBusy(mark);
    try {
      const found = await api.post(`/bots/${bot}/matches`, { uids });
      const lost = found.filter((m) => m.state === "unmatched").length;
      message.success(`匹配完成：${found.length - lost} 人已匹配，${lost} 人未匹配`);
    } catch (e) {
      message.error(errorText(e));
    }
    setBusy(null);
    await qc.invalidateQueries({ queryKey: ["matches"] });
  };

  const options = (bots.data?.items ?? []).map((b) => ({ value: b.id, label: `${b.name}（${b.channel_name}）` }));
  if (chosen && !name && !options.some((o) => o.value === chosen.id)) {
    options.unshift({ value: chosen.id, label: `${chosen.name}（${chosen.channel_name}）` });
  }

  return (
    <>
      <PageHead
        title="账号匹配"
        extra={
          <Button
            type="primary"
            disabled={!rows?.length || busy !== null || chosen?.status !== "ready"}
            loading={busy === "page"}
            onClick={() => void again((rows ?? []).map((m) => m.uid), "page")}
          >
            批量匹配本页
          </Button>
        }
      />
      <ListToolbar>
        <Select
          showSearch
          filterOption={false}
          aria-label="机器人"
          placeholder="选择机器人"
          style={{ width: 240 }}
          value={bot}
          options={options}
          loading={bots.isFetching}
          notFoundContent="暂无机器人"
          onSearch={setName}
          onChange={(v: string) => {
            setPicked(v);
            setName("");
          }}
        />
        <SearchInput value={text} onChange={setText} placeholder="搜索员工姓名、账号" width={200} />
        <CountFilter<Show>
          value={show}
          onChange={setShow}
          options={[
            { value: "all", label: "全部" },
            { value: "matched", label: "已匹配" },
            { value: "unmatched", label: "未匹配" },
          ]}
        />
      </ListToolbar>
      <DataTable<MatchOut>
        rowKey="uid"
        dataSource={rows}
        loading={matches.isLoading || bots.isLoading}
        error={matches.error ?? bots.error}
        onRetry={() => void (bots.error ? bots.refetch() : matches.refetch())}
        pagination={paging.pagination(matches.data?.total)}
        empty={!bot ? "暂无机器人" : q || show !== "all" ? "没有符合条件的员工" : "暂无员工"}
        columns={[
          { title: "员工", minWidth: 160, render: (_, m) => <NameCell name={m.name} sub={m.dept} /> },
          { title: "手机号", width: 140, render: (_, m) => m.phone ?? "—" },
          { title: "匹配状态", width: 130, render: (_, m) => STATE[m.state] },
          { title: "未匹配原因", minWidth: 260, render: (_, m) => [m.reason, m.advice].filter(Boolean).join("，") || "—" },
          { title: "匹配时间", width: 180, dataIndex: "checked_at", render: when },
          {
            title: "操作",
            width: 110,
            render: (_, m) =>
              m.state !== "verified" && (
                <RowActions
                  items={[
                    {
                      key: "again",
                      label: m.state === "pending" ? "匹配" : "重新匹配",
                      primary: true,
                      loading: busy === m.uid,
                      disabled: busy !== null || chosen?.status !== "ready",
                      onClick: () => void again([m.uid], m.uid),
                    },
                  ]}
                />
              ),
          },
        ]}
      />
    </>
  );
}

export default function MatchesPage() {
  return (
    <Manager>
      <Matches />
    </Manager>
  );
}
