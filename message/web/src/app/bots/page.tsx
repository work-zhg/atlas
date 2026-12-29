"use client";

import type { BotRowOut } from "@atlas/api-types/message";
import { DataTable, Icon, ListToolbar, NameCell, PAGE_SIZE, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { BotStatus, CreateBotDrawer, SourceFilters, useSwitchBot } from "@/components/bots";
import { Manager } from "@/components/Manager";
import { when } from "@/lib/format";
import { useBots } from "@/lib/hooks";

function Bots() {
  const router = useRouter();
  const [text, setText] = useState("");
  const [creating, setCreating] = useState(false);
  const [from, setFrom] = useState<{ system?: string; channel?: string }>({});
  const q = useDebounced(text, 300).trim();
  const paging = usePaging(JSON.stringify([q, from]));
  const bots = useBots(paging.page, PAGE_SIZE, { ...from, q: q || undefined });
  const switching = useSwitchBot();
  const filtered = !!q || !!from.system || !!from.channel;

  return (
    <>
      <PageHead
        title={t("common.bots")}
        extra={
          <Button type="primary" icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
            {t("bot.create")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput value={text} onChange={setText} placeholder={t("bot.search")} />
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
        empty={filtered ? t("bot.noMatch") : t("bot.none")}
        columns={[
          { title: t("common.bot"), minWidth: 180, render: (_, b) => <NameCell name={b.name} sub={b.channel_name} /> },
          { title: t("bot.system"), width: 140, dataIndex: "system_name" },
          {
            title: t("common.status"),
            width: 200,
            render: (_, b) => (
              <>
                <BotStatus bot={b} />
                {b.reason && <div className="ms-sub">{b.reason}</div>}
              </>
            ),
          },
          { title: t("bot.createdBy"), width: 120, dataIndex: "created_by" },
          { title: t("bot.lastReceived"), width: 180, dataIndex: "last_in_at", render: when },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, b) => (
              <RowActions
                items={[
                  { key: "records", label: t("bot.records"), primary: true, onClick: () => router.push(`/records?bot=${b.id}`) },
                  b.kind === "app" && { key: "matches", label: t("bot.matches"), onClick: () => router.push(`/matches?bot=${b.id}`) },
                  switching.item(b),
                ]}
              />
            ),
          },
        ]}
      />
      {creating && <CreateBotDrawer onClose={() => setCreating(false)} />}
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
