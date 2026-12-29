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

import { t } from "@/i18n";
import { Manager } from "@/components/Manager";
import { api } from "@/lib/api";
import { when } from "@/lib/format";
import { useBot, useBots, useMatches } from "@/lib/hooks";

type Show = "all" | "matched" | "unmatched";

const SIZE = 20;
const STATE = {
  verified: <Tag color="success">{t("match.verified")}</Tag>,
  matched: <Tag color="success">{t("match.matched")}</Tag>,
  unmatched: <Tag color="warning">{t("match.lost")}</Tag>,
  pending: <Tag>{t("match.waiting")}</Tag>,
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
      message.success(t("match.done", { matched: found.length - lost, lost }));
    } catch (e) {
      message.error(errorText(e));
    }
    setBusy(null);
    await qc.invalidateQueries({ queryKey: ["matches"] });
  };

  const options = (bots.data?.items ?? []).map((b) => ({ value: b.id, label: t("match.botOption", { name: b.name, channel: b.channel_name }) }));
  if (chosen && !name && !options.some((o) => o.value === chosen.id)) {
    options.unshift({ value: chosen.id, label: t("match.botOption", { name: chosen.name, channel: chosen.channel_name }) });
  }

  return (
    <>
      <PageHead
        title={t("bot.matches")}
        extra={
          <Button
            type="primary"
            disabled={!rows?.length || busy !== null || chosen?.status !== "ready"}
            loading={busy === "page"}
            onClick={() => void again((rows ?? []).map((m) => m.uid), "page")}
          >
            {t("match.page")}
          </Button>
        }
      />
      <ListToolbar>
        <Select
          showSearch
          filterOption={false}
          aria-label={t("common.bot")}
          placeholder={t("match.chooseBot")}
          style={{ width: 240 }}
          value={bot}
          options={options}
          loading={bots.isFetching}
          notFoundContent={t("match.noBots")}
          onSearch={setName}
          onChange={(v: string) => {
            setPicked(v);
            setName("");
          }}
        />
        <SearchInput value={text} onChange={setText} placeholder={t("match.search")} width={200} />
        <CountFilter<Show>
          value={show}
          onChange={setShow}
          options={[
            { value: "all", label: t("common.all") },
            { value: "matched", label: t("match.matched") },
            { value: "unmatched", label: t("match.lost") },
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
        empty={!bot ? t("match.noBots") : q || show !== "all" ? t("match.noMatch") : t("match.none")}
        columns={[
          { title: t("match.employee"), minWidth: 160, render: (_, m) => <NameCell name={m.name} sub={m.dept} /> },
          { title: t("match.phone"), width: 140, render: (_, m) => m.phone ?? "—" },
          { title: t("match.status"), width: 130, render: (_, m) => STATE[m.state] },
          { title: t("match.reason"), minWidth: 260, render: (_, m) => [m.reason, m.advice].filter(Boolean).join(t("match.reasonJoin")) || "—" },
          { title: t("match.time"), width: 180, dataIndex: "checked_at", render: when },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, m) =>
              m.state !== "verified" && (
                <RowActions
                  items={[
                    {
                      key: "again",
                      label: m.state === "pending" ? t("match.match") : t("match.again"),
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
