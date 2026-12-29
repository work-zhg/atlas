"use client";

import type { RecordOut } from "@atlas/api-types/message";
import { CountFilter, DataTable, ListToolbar, LoadMore, NameCell, PageHead, SearchInput, useDebounced } from "@atlas/ui";
import { Select, Tag } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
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
    <>
      <PageHead title={t("bot.records")} />
      <ListToolbar>
        <SearchInput value={text} onChange={setText} placeholder={t("record.search")} width={220} />
        <CountFilter<Direction>
          value={direction}
          onChange={(v) => {
            setDirection(v);
            setStatus(undefined);
          }}
          options={[
            { value: "all", label: t("common.all") },
            { value: "in", label: t("record.received") },
            { value: "out", label: t("common.send") },
          ]}
        />
        <SourceFilters {...from} onChange={setFrom} />
        <Select
          allowClear
          aria-label={t("common.status")}
          placeholder={t("common.allStatuses")}
          style={{ width: 140 }}
          value={status}
          options={statuses.data
            ?.filter((s) => direction === "all" || s.direction === direction)
            .map((s) => ({ value: s.code, label: s.name }))}
          onChange={setStatus}
        />
        {bot && (
          <Tag closable onClose={() => router.replace("/records")}>
            {t("record.bot", { name: botName ?? "…" })}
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
        empty={filtered ? t("record.noMatch") : t("record.none")}
        columns={[
          { title: t("record.message"), minWidth: 220, dataIndex: "title" },
          { title: t("record.direction"), width: 80, render: (_, r) => (r.direction === "in" ? t("record.received") : t("common.send")) },
          { title: t("record.userOrGroup"), width: 150, render: (_, r) => (r.people > 1 ? t("record.andOthers", { who: r.who, people: r.people }) : r.who) },
          { title: t("common.bot"), width: 170, render: (_, r) => <NameCell name={r.bot_name ?? t("common.deleted")} sub={r.channel_name} /> },
          { title: t("bot.system"), width: 130, render: (_, r) => r.system_name ?? "—" },
          { title: t("common.status"), width: 120, render: (_, r) => <RecordStatus record={r} /> },
          { title: t("common.time"), width: 180, dataIndex: "at", render: when },
        ]}
      />
      <LoadMore query={records} />
      <RecordDrawer at={shown} onClose={() => setShown(null)} />
    </>
  );
}

export default function RecordsPage() {
  return (
    <Manager>
      <Records />
    </Manager>
  );
}
