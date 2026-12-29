"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Segmented, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { AlertTag, KIND, lasted, logsUrl } from "@/components/alert";
import { AlertDrawer } from "@/components/AlertDrawer";
import { SilenceModal } from "@/components/SilenceModal";
import { monitoring, useCan } from "@/lib/api";
import { type Alert, useAct, useAlerts, useHistory } from "@/lib/monitoring";

const DAYS = [1, 7, 30, 180].map((d) => ({ value: d, label: t("range.days", { count: d }) }));

export default function AlertsPage() {
  const can = useCan();
  const act = useAct();
  const [past, setPast] = useState(false);
  const [search, setSearch] = useState("");
  const [days, setDays] = useState(7);
  const text = useDebounced(search.trim(), 300);
  const paging = usePaging(`${text}|${days}`);
  const [opened, setOpened] = useState<Alert | null>(null);
  const [silencing, setSilencing] = useState<Alert | null>(null);

  const current = useAlerts(!past);
  const history = useHistory(text, days, paging.page, past);
  const q = past ? history : current;
  const kw = search.trim().toLowerCase();
  const rows = past ? history.data?.data : current.data?.data.filter((a) => `${a.name} ${a.object}`.toLowerCase().includes(kw));
  const shown = opened && (q.data?.data.find((a) => a.alert_uuid === opened.alert_uuid) ?? opened);

  return (
    <>
      <PageHead title={t("alert.title")} />
      <ListToolbar>
        <Segmented<boolean>
          value={past}
          onChange={setPast}
          options={[
            { value: false, label: t("alert.open") },
            { value: true, label: t("alert.resolved") },
          ]}
        />
        <SearchInput value={search} onChange={setSearch} placeholder={past ? t("alert.searchName") : t("alert.search")} />
        {past && <Select value={days} onChange={setDays} options={DAYS} style={{ width: 130 }} aria-label={t("range.title")} />}
      </ListToolbar>
      <DataTable<Alert>
        rowKey="alert_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={rows}
        pagination={past ? paging.pagination(history.data?.total) : LOCAL_PAGING}
        onOpen={setOpened}
        empty={kw ? t("alert.noMatch") : t("alert.none")}
        columns={[
          { title: t("alert.alert"), minWidth: 220, render: (_, a) => <NameCell name={a.name} sub={a.object} /> },
          { title: t("common.type"), width: 100, render: (_, a) => KIND[a.kind] },
          {
            title: past ? t("alert.valueBefore") : t("alert.value"),
            minWidth: 220,
            render: (_, a) => (
              <>
                {a.values.join(t("text.join"))}
                <div className={a.values.length ? "ops-sub" : undefined}>{a.condition || a.summary}</div>
              </>
            ),
          },
          { title: t("common.status"), width: 100, render: (_, a) => <AlertTag alert={a} /> },
          { title: t("alert.firedAt"), width: 180, render: (_, a) => dateTime(a.started_at) },
          { title: t("alert.lasted"), width: 140, render: (_, a) => lasted(a) },
          {
            title: t("common.actions"),
            width: 150,
            hidden: past,
            render: (_, a) => (
              <RowActions
                items={[
                  a.silence
                    ? {
                        key: "unsilence",
                        label: t("alert.unsilence"),
                        primary: true,
                        disabled: !can.write,
                        hint: can.hint,
                        onClick: () => void act(() => monitoring.post("/monitoring/alerts/unsilence", { alert_uuids: [a.alert_uuid] }), t("alert.unsilenced")),
                      }
                    : { key: "silence", label: t("alert.silence"), primary: true, disabled: !can.write, hint: can.hint, onClick: () => setSilencing(a) },
                  !!a.service && { key: "logs", label: t("alert.logs"), primary: true, onClick: () => window.location.assign(logsUrl(a)!) },
                ]}
              />
            ),
          },
        ]}
      />
      {shown && <AlertDrawer alert={shown} onSilence={() => setSilencing(shown)} onClose={() => setOpened(null)} />}
      {silencing && <SilenceModal alert={silencing} onClose={() => setSilencing(null)} />}
    </>
  );
}
