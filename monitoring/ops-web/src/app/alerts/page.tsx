"use client";

import { dateTime } from "@atlas/ops-ui";
import { DataTable, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Segmented, Select } from "antd";
import { useState } from "react";

import { AlertTag, KIND, lasted, logsUrl } from "@/components/alert";
import { AlertDrawer } from "@/components/AlertDrawer";
import { SilenceModal } from "@/components/SilenceModal";
import { monitoring, useCan } from "@/lib/api";
import { type Alert, useAct, useAlerts, useHistory } from "@/lib/monitoring";

const DAYS = [1, 7, 30, 180].map((d) => ({ value: d, label: `最近 ${d} 天` }));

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
      <PageHead title="告警列表" />
      <ListToolbar>
        <Segmented<boolean>
          value={past}
          onChange={setPast}
          options={[
            { value: false, label: "未恢复" },
            { value: true, label: "已恢复" },
          ]}
        />
        <SearchInput value={search} onChange={setSearch} placeholder={past ? "搜索告警名称" : "搜索告警名称、对象"} />
        {past && <Select value={days} onChange={setDays} options={DAYS} style={{ width: 130 }} aria-label="时间范围" />}
      </ListToolbar>
      <DataTable<Alert>
        rowKey="alert_uuid"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={rows}
        pagination={past ? paging.pagination(history.data?.total) : LOCAL_PAGING}
        onOpen={setOpened}
        empty={kw ? "没有符合条件的告警" : "暂无告警"}
        columns={[
          { title: "告警", minWidth: 220, render: (_, a) => <NameCell name={a.name} sub={a.object} /> },
          { title: "类型", width: 100, render: (_, a) => KIND[a.kind] },
          {
            title: past ? "恢复前的值" : "当前值",
            minWidth: 220,
            render: (_, a) => (
              <>
                {a.values.join("，")}
                <div className={a.values.length ? "ops-sub" : undefined}>{a.condition || a.summary}</div>
              </>
            ),
          },
          { title: "状态", width: 100, render: (_, a) => <AlertTag alert={a} /> },
          { title: "触发时间", width: 180, render: (_, a) => dateTime(a.started_at) },
          { title: "持续时间", width: 140, render: (_, a) => lasted(a) },
          {
            title: "操作",
            width: 150,
            hidden: past,
            render: (_, a) => (
              <RowActions
                items={[
                  a.silence
                    ? {
                        key: "unsilence",
                        label: "取消静默",
                        primary: true,
                        disabled: !can.write,
                        hint: can.hint,
                        onClick: () => void act(() => monitoring.post("/monitoring/alerts/unsilence", { alert_uuids: [a.alert_uuid] }), "已取消静默"),
                      }
                    : { key: "silence", label: "静默", primary: true, disabled: !can.write, hint: can.hint, onClick: () => setSilencing(a) },
                  !!a.service && { key: "logs", label: "日志", primary: true, onClick: () => window.location.assign(logsUrl(a)!) },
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
