"use client";

import { DataTable, ListToolbar, LOCAL_PAGING, PageHead, SearchInput } from "@atlas/ui";
import { Alert, Button, DatePicker, Select, Tag } from "antd";
import dayjs from "dayjs";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { t } from "@/i18n";
import styles from "@/components/logs.module.css";
import { LogDrawer } from "@/components/LogDrawer";
import { RecordsDrawer } from "@/components/RecordsDrawer";
import { Volume } from "@/components/Volume";
import { DEFAULT_LAST, type Filter, isRequestId, LEVEL, type Level, levelOf, type LogLine, toQuery, useLogs, useServices, useVolume } from "@/lib/logs";

const CUSTOM = 0;
const LAST = [
  { value: 15, label: t("range.minutes15") },
  { value: 60, label: t("range.hour1") },
  { value: 360, label: t("range.hours6") },
  { value: 1440, label: t("range.hours24") },
  { value: 10080, label: t("range.days7") },
];
const LEVELS = (Object.keys(LEVEL) as Level[]).map((l) => ({ value: l, label: LEVEL[l].label }));

export default function Page() {
  return (
    <Suspense>
      <SearchPage />
    </Suspense>
  );
}

function read(params: URLSearchParams): Filter {
  const get = (k: string) => params.get(k) ?? "";
  const level = get("level");
  return {
    q: get("q"),
    service: get("service"),
    level: level in LEVEL ? (level as Level) : "",
    last: Number(get("last")) || DEFAULT_LAST,
    from: get("from"),
    to: get("to"),
  };
}

const LONGEST = LAST[LAST.length - 1]!.value;

function SearchPage() {
  const router = useRouter();
  const params = useSearchParams();
  const applied = useMemo(() => read(new URLSearchParams(params)), [params]);
  return <Search key={params.toString()} applied={applied} apply={(f) => router.push(`/search?${write(f)}`)} />;
}

function write(f: Filter): string {
  const out = new URLSearchParams();
  for (const k of ["q", "service", "level"] as const) if (f[k]) out.set(k, f[k].trim());
  if (f.from && f.to) {
    out.set("from", f.from);
    out.set("to", f.to);
  } else out.set("last", String(f.last));
  return out.toString();
}

function Search({ applied, apply }: { applied: Filter; apply: (f: Filter) => void }) {
  const [form, setForm] = useState(applied);
  const [now, setNow] = useState(() => Date.now());
  const query = useMemo(() => toQuery(applied, now), [applied, now]);
  const logs = useLogs(query);
  const volume = useVolume(query);
  const services = useServices();
  const [opened, setOpened] = useState<LogLine | null>(null);
  const [records, setRecords] = useState(false);
  const set = (part: Partial<Filter>) => setForm((f) => ({ ...f, ...part }));

  const retry = () => {
    void logs.refetch();
    void volume.refetch();
    if (services.isError) void services.refetch();
  };
  const submit = () => {
    if (write(form) !== write(applied)) return apply(form);
    if (!form.from) return setNow(Date.now());
    retry();
  };
  const typed = (q: string) => set(isRequestId(q) && !form.from ? { q, last: LONGEST } : { q });

  return (
    <>
      <PageHead title={t("log.title")} extra={<Button onClick={() => setRecords(true)}>{t("record.title")}</Button>} />
      <ListToolbar
        extra={
          <Button type="primary" loading={logs.isFetching} onClick={submit}>
            {t("log.search")}
          </Button>
        }
      >
        <SearchInput value={form.q} onChange={typed} onPressEnter={submit} placeholder={t("log.placeholder")} width={340} maxLength={200} autoFocus />
        <Select
          allowClear
          showSearch
          aria-label={t("log.service")}
          value={form.service || undefined}
          onChange={(v) => set({ service: v ?? "" })}
          options={services.data?.data.map((s) => ({ value: s, label: s }))}
          placeholder={t("log.allServices")}
          style={{ width: 160 }}
        />
        <Select allowClear aria-label={t("log.level")} value={form.level || undefined} onChange={(v) => set({ level: v ?? "" })} options={LEVELS} placeholder={t("log.allLevels")} style={{ width: 110 }} />
        <Select
          value={form.from ? CUSTOM : form.last}
          onChange={(v) => set(v === CUSTOM ? { from: dayjs().subtract(1, "hour").toISOString(), to: dayjs().toISOString() } : { last: v, from: "", to: "" })}
          options={[...LAST, { value: CUSTOM, label: t("range.custom") }]}
          style={{ width: 140 }}
          aria-label={t("range.title")}
        />
        {form.from && (
          <DatePicker.RangePicker
            showTime
            allowClear={false}
            value={[dayjs(form.from), dayjs(form.to)]}
            onChange={(v) => v?.[0] && v[1] && set({ from: v[0].toISOString(), to: v[1].toISOString() })}
          />
        )}
      </ListToolbar>

      {!logs.error && <Volume data={volume.data?.data} error={volume.isFetching ? null : volume.error} onRetry={() => void volume.refetch()} onPick={(from, to) => apply({ ...applied, from, to })} />}
      {logs.data?.truncated && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("log.tooMany", { which: isRequestId(applied.q) ? t("log.earliest") : t("log.latest"), count: logs.data.data.length })}
        />
      )}
      <DataTable<LogLine>
        rowKey={(line) => String(logs.data!.data.indexOf(line))}
        loading={logs.isFetching}
        error={logs.error}
        onRetry={retry}
        dataSource={logs.data?.data}
        pagination={LOCAL_PAGING}
        onOpen={setOpened}
        empty={t("log.none")}
        columns={[
          { title: t("common.time"), width: 180, render: (_, line) => <span className="ops-mono ops-nw">{dayjs(line.at).format("MM-DD HH:mm:ss.SSS")}</span> },
          { title: t("log.level"), width: 80, render: (_, line) => <Tag color={levelOf(line.level).tag}>{levelOf(line.level).label}</Tag> },
          { title: t("log.service"), width: 140, dataIndex: "service" },
          { title: t("common.content"), minWidth: 300, render: (_, line) => <div className={styles.message}>{line.message}</div> },
        ]}
      />
      {opened && (
        <LogDrawer
          line={opened}
          onClose={() => setOpened(null)}
          onRequest={(q) => {
            setOpened(null);
            apply({ q, service: "", level: "", last: LONGEST, from: "", to: "" });
          }}
        />
      )}
      {records && <RecordsDrawer onClose={() => setRecords(false)} />}
    </>
  );
}
