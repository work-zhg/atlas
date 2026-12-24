"use client";

/**
 * 日志查询 · 查日志：贴一个请求编号就搜出这次请求在每个服务里的日志；也能按文字、服务、级别、时间查。
 *
 * ★ 条件都写在地址里：能发给别人，监控告警也能带着服务名链过来。
 */
import { DataTable, Icon, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { Button, DatePicker, Select, Tag } from "antd";
import dayjs from "dayjs";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import styles from "@/components/logs.module.css";
import { Volume } from "@/components/Volume";
import { DEFAULT_LAST, isRequestId, LEVEL, toQuery, useLogs, useServices, useVolume, type Filter, type Level, type LogLine } from "@/lib/logs";

const CUSTOM = 0;
const LAST = [
  { value: 15, label: "最近 15 分钟" },
  { value: 60, label: "最近 1 小时" },
  { value: 360, label: "最近 6 小时" },
  { value: 1440, label: "最近 1 天" },
  { value: 10080, label: "最近 7 天" },
];
const LEVELS = (Object.keys(LEVEL) as Level[]).map((l) => ({ value: l, label: LEVEL[l].label }));

/** useSearchParams 要包在 Suspense 里 */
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

function SearchPage() {
  const router = useRouter();
  const params = useSearchParams();
  const applied = useMemo(() => read(new URLSearchParams(params)), [params]);
  // 地址变了（后退、点柱子、别处链过来）就把输入框换成它的
  return <Search key={params.toString()} applied={applied} apply={(f) => router.push(`/search?${write(f)}`)} asked={params.size > 0} />;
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

function Search({ applied, apply, asked }: { applied: Filter; apply: (f: Filter) => void; asked: boolean }) {
  const [form, setForm] = useState(applied);
  const [now, setNow] = useState(() => Date.now());
  const query = useMemo(() => (asked ? toQuery(applied, now) : null), [asked, applied, now]);
  const logs = useLogs(query);
  const volume = useVolume(query);
  const services = useServices();
  const set = (part: Partial<Filter>) => setForm((f) => ({ ...f, ...part }));

  const submit = (f: Filter) => {
    if (!asked || write(f) !== write(applied)) return apply(f);
    // 条件没变再点一次：重新查。「最近多久」的，时间往前走到现在
    if (!f.from) return setNow(Date.now());
    void logs.refetch();
    void volume.refetch();
  };
  /** 贴编号时多半不知道是什么时候的：查得到的都查 */
  const typed = (q: string) => set(isRequestId(q) && !form.from ? { q, last: LAST[LAST.length - 1]!.value } : { q });

  return (
    <>
      <PageHead title="查日志" sub="贴上报错里的编号，搜出这次请求在每个服务里的日志。每次查询都会记下来" />
      <ListToolbar
        extra={
          <Button type="primary" loading={logs.isFetching} onClick={() => submit(form)}>
            查询
          </Button>
        }
      >
        <SearchInput value={form.q} onChange={typed} onPressEnter={() => submit(form)} placeholder="请求编号，或要找的文字" width={360} maxLength={200} autoFocus />
        <Select
          allowClear
          showSearch
          value={form.service || undefined}
          onChange={(v) => set({ service: v ?? "" })}
          options={services.data?.data.map((s) => ({ value: s, label: s }))}
          placeholder="全部服务"
          style={{ width: 160 }}
        />
        <Select allowClear value={form.level || undefined} onChange={(v) => set({ level: v ?? "" })} options={LEVELS} placeholder="全部级别" style={{ width: 110 }} />
        <Select
          value={form.from ? CUSTOM : form.last}
          onChange={(v) => set(v === CUSTOM ? { from: dayjs().subtract(1, "hour").toISOString(), to: dayjs().toISOString() } : { last: v, from: "", to: "" })}
          options={[...LAST, { value: CUSTOM, label: "自己选时间" }]}
          style={{ width: 140 }}
          aria-label="时间范围"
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

      {/* 两个都没查成时，下面的表里会说 */}
      {asked && !logs.error && <Volume data={volume.data?.data} error={volume.error} onPick={(from, to) => apply({ ...applied, from, to })} />}
      {logs.data?.truncated && (
        <div className="ops-muted" style={{ marginBottom: 8 }}>
          只显示{isRequestId(applied.q) ? "最早" : "最近"}的 {logs.data.data.length} 行，后面还有。缩短时间范围，或再加一个条件。
        </div>
      )}
      <DataTable<LogLine>
        // 日志没有编号，同一毫秒会有好几行：这一次的结果不会变，用第几行就行
        rowKey={(line) => String(logs.data!.data.indexOf(line))}
        loading={logs.isFetching}
        error={logs.error}
        onRetry={() => void logs.refetch()}
        dataSource={logs.data?.data}
        empty={asked ? "没有查到。看看时间范围够不够大，编号是不是复制全了" : "填上条件，点「查询」"}
        expandable={{ expandRowByClick: true, expandedRowRender: (line) => <Fields line={line} onRequest={(q) => apply({ ...applied, q, service: "", level: "", last: LAST[LAST.length - 1]!.value, from: "", to: "" })} /> }}
        columns={[
          { title: "时间", width: 180, render: (_, line) => <span className="ops-mono ops-nw">{dayjs(line.at).format("MM-DD HH:mm:ss.SSS")}</span> },
          { title: "级别", width: 80, render: (_, line) => <Tag color={LEVEL[line.level].tag}>{LEVEL[line.level].label}</Tag> },
          { title: "服务", width: 140, dataIndex: "service" },
          { title: "内容", render: (_, line) => <div className={styles.message}>{line.message}</div> },
        ]}
      />
    </>
  );
}

/** 一行日志的全部字段 */
function Fields({ line, onRequest }: { line: LogLine; onRequest: (id: string) => void }) {
  return (
    <dl className={styles.fields}>
      <dt>内容</dt>
      <dd>{line.message}</dd>
      {Object.entries(line.fields).map(([name, value]) => (
        <div key={name} style={{ display: "contents" }}>
          <dt>{name}</dt>
          <dd>
            {value}
            {(name === "request_id" || name === "caused_by") && (
              <Button type="link" size="small" icon={<Icon name="search" size={12} />} onClick={() => onRequest(value)}>
                看这次请求的全部日志
              </Button>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
