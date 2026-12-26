"use client";

import type { MatchOut } from "@atlas/api-types/message";
import {
  CountFilter,
  DataTable,
  errorText,
  ListToolbar,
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
  verified: <Tag color="success">已匹配（本人验证）</Tag>,
  matched: <Tag color="success">已匹配（手机号）</Tag>,
  unmatched: <Tag color="warning">未匹配</Tag>,
  pending: <Tag>尚未匹配</Tag>,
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
  const bots = useBots(1, SIZE, { q: useDebounced(name, 300).trim() || undefined });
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
    <div className="ms-page ms-wide">
      <PageHead
        title="账号匹配"
        sub="员工能否通过机器人接收通知。发送通知时按手机号自动匹配，也可以在此提前匹配"
        extra={
          <Button
            type="primary"
            disabled={!rows?.length || busy !== null || chosen?.status !== "ready"}
            loading={busy === "page"}
            onClick={() => void again((rows ?? []).map((m) => m.uid), "page")}
          >
            匹配本页员工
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
          notFoundContent="没有机器人"
          onSearch={setName}
          onChange={(v: string) => {
            setPicked(v);
            setName("");
          }}
        />
        <SearchInput value={text} onChange={setText} placeholder="搜索员工姓名或账号" width={200} />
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
        empty={!bot ? "暂无机器人，添加后才能匹配账号" : q || show !== "all" ? "没有符合条件的员工" : "暂无员工"}
        columns={[
          { title: "员工", dataIndex: "name" },
          { title: "部门", dataIndex: "dept", render: (v) => v ?? "—" },
          { title: "手机号", dataIndex: "phone", width: 130, render: (v) => v ?? "—" },
          {
            title: "匹配状态",
            minWidth: 200,
            render: (_, m) => (
              <>
                {STATE[m.state]}
                {m.reason && <div className="ms-muted ms-xs">{m.reason}</div>}
              </>
            ),
          },
          { title: "处理建议", dataIndex: "advice", minWidth: 200, render: (v) => v ?? "—" },
          { title: "匹配时间", dataIndex: "checked_at", width: 170, render: when },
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
    </div>
  );
}

export default function MatchesPage() {
  return (
    <Manager>
      <Matches />
    </Manager>
  );
}
