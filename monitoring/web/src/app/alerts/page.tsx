"use client";

import type { AlertRow, Level } from "@atlas/api-types/monitoring";
import { CountFilter, DataTable, dateTime, ListToolbar, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Select } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AlertDrawer } from "@/components/AlertDrawer";
import styles from "@/components/biz.module.css";
import { DataLate } from "@/components/data";
import { SilenceModal } from "@/components/SilenceModal";
import { AlertTag, LEVEL, LevelTag } from "@/components/tags";
import { t } from "@/i18n";
import { useAct } from "@/lib/act";
import { api } from "@/lib/api";
import { useAlerts } from "@/lib/hooks";

type Group = "open" | "ended";

const SEVERE_FIRST: Level[] = ["critical", "warning"];

function Alerts() {
  const router = useRouter();
  const opened = useSearchParams().get("id");
  const act = useAct();
  const [group, setGroup] = useState<Group>("open");
  const [typed, setTyped] = useState("");
  const [level, setLevel] = useState<Level>();
  const [silencing, setSilencing] = useState<string | null>(null);
  const search = useDebounced(typed.trim(), 300);
  const ended = group === "ended";
  const paging = usePaging(JSON.stringify([group, search, level]));
  const { data, error, isLoading, refetch } = useAlerts({ ended, search, level }, paging.page);
  const filtered = !!(search || level);

  const open = (id: string | null) => router.replace(id ? `/alerts?id=${id}` : "/alerts", { scroll: false });
  const wake = (id: string) => void act(() => api.del(`/alerts/${id}/silence`), t("silence.undone"));

  return (
    <>
      <PageHead title={t("alert.list")} />
      <DataLate until={data?.late} />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("alert.search")} />
        <CountFilter<Group>
          value={group}
          onChange={setGroup}
          options={[
            { value: "open", label: t("alert.open") },
            { value: "ended", label: t("alert.recovered") },
          ]}
        />
        <Select<Level>
          allowClear
          value={level}
          onChange={setLevel}
          placeholder={t("level.all")}
          aria-label={t("level.title")}
          popupMatchSelectWidth={false}
          style={{ minWidth: 130 }}
          options={SEVERE_FIRST.map((value) => ({ value, label: LEVEL[value] }))}
        />
      </ListToolbar>
      <DataTable<AlertRow>
        rowKey="alert_uuid"
        dataSource={data?.data}
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={filtered ? t("alert.noMatch") : t("alert.none")}
        pagination={paging.pagination(data?.total)}
        onOpen={(a) => open(a.alert_uuid)}
        scroll={{ x: "max-content" }}
        columns={[
          { title: t("alert.one"), minWidth: 200, render: (_, a) => <NameCell name={a.name} sub={a.object} /> },
          { title: t("level.title"), width: 100, render: (_, a) => <LevelTag level={a.level} /> },
          {
            title: ended ? t("alert.lastValue") : t("alert.value"),
            minWidth: 200,
            render: (_, a) => (
              <>
                <b>{a.value}</b>
                <div className={styles.sub}>{a.condition}</div>
              </>
            ),
          },
          { title: t("common.status"), width: 110, render: (_, a) => <AlertTag state={a.state} /> },
          { title: t("alert.firedAt"), width: 180, render: (_, a) => dateTime(a.started_at) },
          ended
            ? { title: t("alert.recoveredAt"), width: 180, render: (_, a) => dateTime(a.ended_at) }
            : {
                title: t("common.actions"),
                width: 120,
                render: (_, a) => (
                  <RowActions
                    items={[
                      a.state === "silenced"
                        ? { key: "wake", label: t("silence.undo"), primary: true, onClick: () => wake(a.alert_uuid) }
                        : { key: "silence", label: t("silence.do"), primary: true, onClick: () => setSilencing(a.alert_uuid) },
                    ]}
                  />
                ),
              },
        ]}
      />
      {opened && <AlertDrawer key={opened} id={opened} onSilence={() => setSilencing(opened)} onWake={() => wake(opened)} onClose={() => open(null)} />}
      {silencing && <SilenceModal id={silencing} onClose={() => setSilencing(null)} />}
    </>
  );
}

export default function AlertsPage() {
  return (
    <Suspense>
      <Alerts />
    </Suspense>
  );
}
