"use client";

import { usePathParams } from "@atlas/site";
import { errorText, Icon, type IconName, useDebounced } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, InputNumber, Result, Select, Spin, Switch, Tooltip } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState, type DragEvent } from "react";

import { ChartBody, preloadCharts } from "@/components/ChartBody";
import { cardStyle, titleStyle } from "@/components/ChartCard";
import { FailureView, FieldType } from "@/components/common";
import { useFieldValues } from "@/components/FilterBar";
import { MetricFormats } from "@/components/MetricFormat";
import { BG_SWATCHES, Seg, Swatches, TEXT_SWATCHES } from "@/components/StyleControls";
import { api } from "@/lib/api";
import { CHART_TYPES, TYPE_INFO, missingSlot, queryParts, refill, slotsOf, type SlotValues } from "@/lib/charts";
import { TYPE_TEXT } from "@/lib/format";
import { useDashboardToEdit, useDataset, useDatasets } from "@/lib/hooks";
import type {
  CardStyle,
  Chart,
  ChartType,
  ChartViewSpec,
  Condition,
  DataType,
  Dataset,
  Grain,
  MetricProps,
  RefLine,
  StructuredQuery,
} from "@/lib/types";

interface Draft {
  version: number;
  dataset: string | null;
  type: ChartType;
  slots: SlotValues;
  grains: Record<string, Grain>;
  pool: { dims: string[]; metrics: string[] };
  filters: Condition[];
  sort: { by: string; dir: "asc" | "desc" } | null;
  limit: number;
  top: number | null;
  title: string;
  options: NonNullable<ChartViewSpec["options"]>;
  metricProps: Record<string, MetricProps>;
  cardStyle: CardStyle;
  width: number;
  height: number;
}

const TYPE_ICON: Record<ChartType, IconName> = {
  Line: "cLine",
  Area: "cArea",
  Column: "cColumn",
  Bar: "cBar",
  Pie: "cPie",
  Scatter: "cScatter",
  DualAxes: "cDual",
  Funnel: "cFunnel",
  Radar: "cRadar",
  Heatmap: "cHeatmap",
  Kpi: "cKpi",
  Table: "cTable",
};

const READABLE = { readable: "yes", size: 50 } as const;

const GRAIN_TEXT: Record<Grain, string> = { day: "按日", week: "按周", month: "按月", quarter: "按季", year: "按年" };

function draftOf(version: number, chart: Chart | undefined, dataset: string | null): Draft {
  if (!chart) {
    return {
      version,
      dataset,
      type: "Line",
      slots: {},
      grains: {},
      pool: { dims: [], metrics: [] },
      filters: [],
      sort: null,
      limit: 1000,
      top: null,
      title: "",
      options: {},
      metricProps: {},
      cardStyle: {},
      width: 6,
      height: 270,
    };
  }
  const q = chart.query;
  return {
    version,
    dataset: q.dataset,
    type: chart.view.type,
    slots: slotsOf(chart.view.type, q),
    grains: Object.fromEntries(q.dims.filter((d) => d.grain).map((d) => [d.field, d.grain as Grain])),
    pool: { dims: q.dims.map((d) => d.field), metrics: [...q.metrics] },
    filters: q.filters ?? [],
    sort: q.sort,
    limit: q.limit,
    top: q.top,
    title: chart.title,
    options: chart.view.options ?? {},
    metricProps: chart.view.metric_props ?? {},
    cardStyle: chart.card_style ?? {},
    width: chart.width,
    height: chart.height,
  };
}

function queryOf(d: Draft, ds: Dataset | undefined): StructuredQuery | null {
  if (!d.dataset) return null;
  const parts = queryParts(d.type, d.slots);
  const timeFields = new Set(ds?.fields.filter((f) => f.kind === "time").map((f) => f.code));
  const sortOk =
    d.sort &&
    ((d.sort.by[0] === "d" && Number(d.sort.by.slice(1)) < parts.dims.length) ||
      (d.sort.by[0] === "m" && Number(d.sort.by.slice(1)) < parts.metrics.length));
  return {
    dataset: d.dataset,
    dims: parts.dims.map((f) => ({
      field: f,
      grain: timeFields.has(f) && ds?.source === "table" ? (d.grains[f] ?? (ds.time_grain === "day" ? "day" : "month")) : null,
    })),
    metrics: parts.metrics,
    filters: d.filters.filter((c) => c.values.length),
    sort: sortOk ? d.sort : null,
    limit: d.limit,
    top: ds?.source === "promql" ? d.top : null,
  };
}

export default function ChartEditorPage() {
  const params = usePathParams("/editor/[dashboard]/[chart]");
  const isNew = params.chart === "new";
  const preset = useSearchParams().get("dataset");
  const router = useRouter();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { board, error } = useDashboardToEdit(params.dashboard);
  const { data: readable } = useDatasets(READABLE, isNew);
  const { data: presetDs, isLoading: presetLoading } = useDataset(isNew ? (preset ?? undefined) : undefined);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const { data: ds } = useDataset(draft?.dataset ?? undefined);
  useEffect(preloadCharts, []);

  useEffect(() => {
    if (!board || error || draft) return;
    const chart = board.charts.find((c) => c.chart_uuid === params.chart);
    if (!isNew && !chart) return;
    if (isNew && (!readable || presetLoading)) return;
    const first = presetDs?.readable ? presetDs.dataset_uuid : (readable?.items[0]?.dataset_uuid ?? null);
    setDraft(draftOf(board.version, chart, chart?.query.dataset ?? first));
  }, [board, draft, error, isNew, params.chart, presetDs, presetLoading, readable]);

  const query = useMemo(() => (draft ? queryOf(draft, ds) : null), [draft, ds]);
  const missing = draft ? missingSlot(draft.type, draft.slots) : null;
  const defaults = useMemo(
    () => Object.fromEntries((board?.filters ?? []).map((f) => [f.filter_uuid, f.props.default ?? (f.kind === "time" ? "all" : [])])),
    [board?.filters],
  );
  const viewSpec: ChartViewSpec | null = draft ? { type: draft.type, options: draft.options, metric_props: draft.metricProps } : null;
  const preview = useQuery({
    queryKey: ["preview", params.dashboard, params.chart, JSON.stringify(query), JSON.stringify(draft?.options.compare ?? null), defaults],
    queryFn: () =>
      api.post("/query", {
        query,
        dashboard: params.dashboard,
        chart: isNew ? null : params.chart,
        filters: defaults,
        compare: draft?.type === "Kpi" ? (draft.options.compare ?? null) : null,
      }),
    enabled: !!query && !missing,
  });
  const spark = useQuery({
    queryKey: ["preview-spark", params.dashboard, JSON.stringify(query), defaults],
    queryFn: () =>
      api.post("/query", { query, dashboard: params.dashboard, filters: defaults, variant: "spark" }),
    enabled: !!query && !missing && draft?.type === "Kpi" && !!draft.options.spark,
  });

  if (!board || !draft) {
    if (!error) return <Spin style={{ display: "block", margin: "120px auto" }} />;
    const missingBoard = error instanceof ApiError && error.status === 404;
    return <Result status={missingBoard ? "404" : "error"} title={missingBoard ? "看板不存在" : "看板没有取到"} subTitle={errorText(error)} />;
  }
  if (!board.editable) return <Result status="403" title="无编辑权限" />;

  const set = (patch: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const setSlots = (slots: SlotValues) =>
    setDraft((d) => {
      if (!d) return d;
      const parts = queryParts(d.type, slots);
      const keep = (list: string[], placed: string[]) => [...placed, ...list.filter((x) => !placed.includes(x))];
      return { ...d, slots, pool: { dims: keep(d.pool.dims, parts.dims), metrics: keep(d.pool.metrics, parts.metrics) } };
    });
  const changeType = (type: ChartType) =>
    setDraft((d) => (d ? { ...d, type, slots: refill(type, d.pool), sort: null } : d));
  const removeFrom = (slot: string, value: string) =>
    setDraft((d) => {
      if (!d) return d;
      const slots = { ...d.slots, [slot]: (d.slots[slot] ?? []).filter((x) => x !== value) };
      return {
        ...d,
        slots,
        pool: { dims: d.pool.dims.filter((x) => x !== value), metrics: d.pool.metrics.filter((x) => x !== value) },
      };
    });

  const metricsOf = (ids: string[]) =>
    ids.map((id) => ds?.metrics.find((m) => m.metric_uuid === id)).filter((m): m is NonNullable<typeof m> => !!m);
  const parts = queryParts(draft.type, draft.slots);
  const autoTitle = (() => {
    const ms = metricsOf(parts.metrics).map((m) => draft.metricProps[m.metric_uuid]?.label || m.name);
    const dims = parts.dims.slice(1).map((c) => ds?.fields.find((f) => f.code === c)?.label ?? c);
    return ms.length ? `${ms.join("、")}${dims.length ? `（按${dims.join("、")}）` : ""}` : "新图表";
  })();

  const save = async () => {
    if (!query || !viewSpec || missing) {
      message.warning(missing ?? "请选择数据集");
      return;
    }
    setSaving(true);
    try {
      const body = {
        title: draft.title.trim() || autoTitle,
        query,
        view: viewSpec,
        width: draft.width,
        height: draft.height,
        card_style: Object.keys(draft.cardStyle).length ? draft.cardStyle : null,
        version: draft.version,
      };
      if (isNew) await api.post(`/dashboards/${board.dashboard_uuid}/charts`, body);
      else await api.put(`/dashboards/${board.dashboard_uuid}/charts/${params.chart}`, body);
      await qc.invalidateQueries({ queryKey: ["dashboard", board.dashboard_uuid] });
      message.success(`已保存到「${board.name}」`);
      router.push(`/dashboards/${board.dashboard_uuid}/edit`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") message.error("看板已被其他人修改，请刷新后重试");
      else message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const out = preview.data;
  const fakeChart: Chart = {
    chart_uuid: params.chart,
    title: draft.title || autoTitle,
    query: query ?? { dataset: "", dims: [], metrics: [], filters: [], sort: null, limit: 1000, top: null },
    view: viewSpec!,
    width: draft.width,
    height: draft.height,
    card_style: draft.cardStyle,
    position: 0,
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", flex: 1, minWidth: 0 }}>
      <div className="rp-editor-head">
        <Link href={`/dashboards/${board.dashboard_uuid}/edit`} className="rp-row" style={{ color: "var(--fg-2)" }}>
          <Icon name="back" size={15} />
          {board.name}
        </Link>
        <b>{draft.title || autoTitle}</b>
        <span className="rp-grow" />
        <Link href={`/dashboards/${board.dashboard_uuid}/edit`}>
          <Button>取消</Button>
        </Link>
        <Button type="primary" icon={<Icon name="check" size={14} />} loading={saving} onClick={save}>
          保存
        </Button>
      </div>
      <div className="rp-editor" style={{ flex: 1 }}>
        <FieldsColumn
          draft={draft}
          ds={ds}
          onDataset={(id) =>
            set({ dataset: id, slots: {}, pool: { dims: [], metrics: [] }, filters: [], sort: null, top: null, metricProps: {}, grains: {} })
          }
        />
        <SlotsColumn draft={draft} ds={ds} setSlots={setSlots} removeFrom={removeFrom} set={set} />
        <section className="preview">
          <div className="rp-card" style={{ ...cardStyle(board.style, fakeChart) }}>
            {draft.cardStyle.show !== false && (
              <div className="rp-card-head">
                <span className="rp-card-title" style={titleStyle(board.style, fakeChart)}>
                  {fakeChart.title}
                </span>
              </div>
            )}
            <div className="rp-card-body" style={{ minHeight: draft.type === "Kpi" ? undefined : draft.height }}>
              {missing ? (
                <div className="rp-msg" style={{ height: draft.height }}>
                  <span className="rp-muted">{missing}</span>
                </div>
              ) : !out ? (
                <div className="rp-msg" style={{ height: draft.height }}>
                  <span className="rp-spin" />
                </div>
              ) : !out.ok ? (
                <FailureView failure={out.failure} onRetry={() => void preview.refetch()} retrying={preview.isFetching} />
              ) : out.result ? (
                <ChartBody
                  view={viewSpec!}
                  result={out.result}
                  spark={spark.data?.ok ? spark.data.result : null}
                  height={draft.height}
                />
              ) : null}
            </div>
          </div>
          {out?.ok && out.result && (
            <div className="rp-xs rp-muted rp-row rp-wrap" style={{ marginTop: 8, justifyContent: "flex-end" }}>
              {out.skipped.length > 0 && <span>未应用筛选：{out.skipped.map((s) => s.title).join("、")} ·</span>}
              {out.result.truncated ? <span className="rp-warn-text">仅前 {out.result.limit} 行</span> : <span>{out.result.rows.length} 行</span>}
            </div>
          )}
        </section>
        <PropsColumn draft={draft} ds={ds} set={set} changeType={changeType} metrics={metricsOf(parts.metrics)} />
      </div>
    </div>
  );
}

function FieldsColumn({
  draft,
  ds,
  onDataset,
}: {
  draft: Draft;
  ds: Dataset | undefined;
  onDataset: (id: string) => void;
}) {
  const [q, setQ] = useState("");
  const match = (s: string) => !q || s.toLowerCase().includes(q.toLowerCase());
  const [typed, setTyped] = useState("");
  const dsQ = useDebounced(typed.trim(), 300);
  const { data: found, isFetching } = useDatasets(dsQ ? { ...READABLE, q: dsQ } : READABLE);
  const candidates: Pick<Dataset, "dataset_uuid" | "name" | "conn_name">[] = found?.items ?? [];
  const groups = new Map<string, { value: string; label: string }[]>();
  const current = ds && !candidates.some((d) => d.dataset_uuid === ds.dataset_uuid) ? [ds] : [];
  for (const d of [...current, ...candidates]) {
    const g = d.conn_name ?? "数据源";
    groups.set(g, [...(groups.get(g) ?? []), { value: d.dataset_uuid, label: d.name }]);
  }
  const drag = (e: DragEvent, kind: "dim" | "metric", value: string) => {
    e.dataTransfer.setData("text/plain", JSON.stringify({ kind, value }));
  };
  const dims = (ds?.fields ?? []).filter((f) => f.kind !== "number" && !f.hidden && match(f.label));
  const metrics = (ds?.metrics ?? []).filter((m) => match(m.name));
  return (
    <section>
      <div className="rp-sec-title">数据集</div>
      <Select
        showSearch
        style={{ width: "100%" }}
        value={draft.dataset ?? undefined}
        placeholder="选择数据集"
        filterOption={false}
        onSearch={setTyped}
        loading={isFetching}
        notFoundContent={dsQ ? "没有符合条件的数据集" : "暂无可查看的数据集"}
        onChange={(id: string) => {
          setTyped("");
          onDataset(id);
        }}
        options={[...groups.entries()].map(([label, options]) => ({ label, options }))}
      />
      {ds && (
        <div className="rp-xs rp-muted" style={{ margin: "6px 0 10px" }}>
          <span className="rp-pill">{ds.visibility === "public" ? "公开" : "私有"}</span> {ds.conn_name} ·{" "}
          <span className="rp-mono">{ds.source === "promql" ? "PromQL" : ds.table}</span>
        </div>
      )}
      <Input size="small" allowClear placeholder="搜索字段、指标" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="rp-sec-title">维度</div>
      {dims.map((f) => (
        <div
          key={f.code}
          className="rp-field-item"
          draggable={!f.missing}
          data-lost={f.missing ? "1" : undefined}
          onDragStart={(e) => drag(e, "dim", f.code)}
          title={f.missing ? "字段已不存在" : f.code}
        >
          <FieldType kind={f.kind} />
          {f.label}
          {f.kind === "time" && ds?.source === "table" && <span className="t">{ds.time_grain === "day" ? "按日" : "按月"}</span>}
          {f.missing && <span className="t rp-bad">字段变更</span>}
        </div>
      ))}
      <div className="rp-sec-title">指标</div>
      {metrics.map((m) => {
        const lost = m.cols.some((c) => ds?.schema.missing.includes(c)) || !!m.error;
        return (
          <Tooltip key={m.metric_uuid} title={<>{m.display}{m.description && <div>{m.description}</div>}</>} placement="right">
            <div
              className="rp-field-item"
              draggable={!lost}
              data-lost={lost ? "1" : undefined}
              onDragStart={(e) => drag(e, "metric", m.metric_uuid)}
            >
              <FieldType kind="metric" />
              {m.name}
              <span className={`t ${lost ? "rp-bad" : ""}`}>{lost ? "字段变更" : TYPE_TEXT[m.data_type]}</span>
            </div>
          </Tooltip>
        );
      })}
    </section>
  );
}

function SlotsColumn({
  draft,
  ds,
  setSlots,
  removeFrom,
  set,
}: {
  draft: Draft;
  ds: Dataset | undefined;
  setSlots: (s: SlotValues) => void;
  removeFrom: (slot: string, value: string) => void;
  set: (p: Partial<Draft>) => void;
}) {
  const [over, setOver] = useState<string | null>(null);
  const info = TYPE_INFO[draft.type];
  const dimOptions = (ds?.fields ?? [])
    .filter((f) => f.kind !== "number" && !f.hidden && !f.missing)
    .map((f) => ({ value: f.code, label: `${f.label}${f.kind === "time" ? "（时间）" : ""}` }));
  const metricOptions = (ds?.metrics ?? [])
    .filter((m) => !m.error && !m.cols.some((c) => ds?.schema.missing.includes(c)))
    .map((m) => ({ value: m.metric_uuid, label: m.name }));
  const put = (slot: string, idx: number, value: string) => {
    const list = [...(draft.slots[slot] ?? [])];
    list[idx] = value;
    setSlots({ ...draft.slots, [slot]: list.filter(Boolean) });
  };
  const parts = queryParts(draft.type, draft.slots);
  const columns = [
    ...parts.dims.map((c, i) => ({ value: `d${i}`, label: ds?.fields.find((f) => f.code === c)?.label ?? c })),
    ...parts.metrics.map((m, i) => ({ value: `m${i}`, label: ds?.metrics.find((x) => x.metric_uuid === m)?.name ?? m })),
  ];
  return (
    <section>
      <div className="rp-sec-title">字段</div>
      {info.slots.map((s) => {
        const values = draft.slots[s.key] ?? [];
        const rows = values.length < s.max ? [...values, ""] : values;
        return (
          <div
            key={s.key}
            className="rp-slot"
            data-over={over === s.key ? "1" : undefined}
            onDragOver={(e) => {
              e.preventDefault();
              setOver(s.key);
            }}
            onDragLeave={() => setOver(null)}
            onDrop={(e) => {
              e.preventDefault();
              setOver(null);
              try {
                const item = JSON.parse(e.dataTransfer.getData("text/plain")) as { kind: string; value: string };
                if (item.kind !== s.kind) return;
                const list = values.includes(item.value) ? values : [...values, item.value].slice(-s.max);
                setSlots({ ...draft.slots, [s.key]: list });
              } catch {
              }
            }}
          >
            <div className="rp-slot-h">
              {s.label}
              {s.min > 0 && <span style={{ color: "var(--danger)" }}>*</span>}
            </div>
            {rows.map((v, i) => {
              const isTime = !!v && ds?.source === "table" && ds.fields.find((f) => f.code === v)?.kind === "time";
              const grains: Grain[] = ds?.time_grain === "month" && v === ds?.time_field ? ["month", "quarter", "year"] : ["day", "week", "month", "quarter", "year"];
              return (
                <div key={`${v}-${i}`} className="rp-row" style={{ marginTop: i ? 6 : 0 }}>
                  <Select
                    size="small"
                    style={{ flex: 1, minWidth: 0 }}
                    placeholder={i ? "添加" : s.kind === "dim" ? "选择维度" : "选择指标"}
                    value={v || undefined}
                    onChange={(nv: string) => put(s.key, i, nv)}
                    options={s.kind === "dim" ? dimOptions : metricOptions}
                    showSearch
                    optionFilterProp="label"
                  />
                  {isTime && (
                    <Select
                      size="small"
                      style={{ width: 76 }}
                      value={draft.grains[v] ?? (ds?.time_grain === "day" ? "day" : "month")}
                      onChange={(g: Grain) => set({ grains: { ...draft.grains, [v]: g } })}
                      options={grains.map((g) => ({ value: g, label: GRAIN_TEXT[g] }))}
                    />
                  )}
                  {v && (
                    <Button size="small" type="text" icon={<Icon name="x" size={13} />} aria-label="移除" onClick={() => removeFrom(s.key, v)} />
                  )}
                </div>
              );
            })}
          </div>
        );
      })}
      <div className="rp-sec-title">筛选</div>
      {draft.filters.map((c, i) => (
        <ChartFilter
          key={i}
          ds={ds}
          cond={c}
          dimOptions={dimOptions.filter((o) => ds?.fields.find((f) => f.code === o.value)?.kind === "dimension")}
          onChange={(nc) => set({ filters: draft.filters.map((x, j) => (j === i ? nc : x)) })}
          onRemove={() => set({ filters: draft.filters.filter((_, j) => j !== i) })}
        />
      ))}
      <Select
        size="small"
        style={{ width: "100%" }}
        placeholder="＋ 添加筛选…"
        value={null}
        onChange={(code: string) => set({ filters: [...draft.filters, { field: code, op: "in", values: [], source: "chart" }] })}
        options={dimOptions.filter((o) => ds?.fields.find((f) => f.code === o.value)?.kind === "dimension")}
      />
      <div className="rp-sec-title">排序与条数</div>
      <Select
        size="small"
        style={{ width: "100%" }}
        value={draft.sort ? `${draft.sort.by}:${draft.sort.dir}` : "__default"}
        onChange={(v: string) => {
          if (v === "__default") set({ sort: null });
          else {
            const [by, dir] = v.split(":") as [string, "asc" | "desc"];
            set({ sort: { by, dir } });
          }
        }}
        options={[
          { value: "__default", label: "默认顺序" },
          ...columns.flatMap((c) => [
            { value: `${c.value}:desc`, label: `${c.label} 降序` },
            { value: `${c.value}:asc`, label: `${c.label} 升序` },
          ]),
        ]}
      />
      {!(ds?.source === "promql" && parts.dims.some((c) => c === ds.time_field)) && (
        <div className="rp-row" style={{ marginTop: 8 }}>
          <span className="rp-sm">最多</span>
          <InputNumber size="small" min={1} max={5000} value={draft.limit} onChange={(v) => v && set({ limit: v })} />
          <span className="rp-sm">行</span>
        </div>
      )}
      {ds?.source === "promql" && (
        <div className="rp-row" style={{ marginTop: 8 }}>
          <span className="rp-sm">仅显示前</span>
          <InputNumber size="small" min={1} max={50} value={draft.top} placeholder="全部" onChange={(v) => set({ top: v })} />
          <span className="rp-sm">个</span>
        </div>
      )}
    </section>
  );
}

function ChartFilter({
  ds,
  cond,
  dimOptions,
  onChange,
  onRemove,
}: {
  ds: Dataset | undefined;
  cond: Condition;
  dimOptions: { value: string; label: string }[];
  onChange: (c: Condition) => void;
  onRemove: () => void;
}) {
  const { data } = useFieldValues(ds?.dataset_uuid ?? null, cond.field);
  return (
    <div className="rp-slot">
      <div className="rp-row">
        <Select size="small" style={{ flex: 1 }} value={cond.field} onChange={(f: string) => onChange({ ...cond, field: f, values: [] })} options={dimOptions} />
        <Select
          size="small"
          style={{ width: 80 }}
          value={cond.op === "not_in" ? "not_in" : "in"}
          onChange={(op: "in" | "not_in") => onChange({ ...cond, op })}
          options={[
            { value: "in", label: "属于" },
            { value: "not_in", label: "不属于" },
          ]}
        />
        <Button size="small" type="text" icon={<Icon name="x" size={13} />} onClick={onRemove} aria-label="移除筛选" />
      </div>
      <Select
        size="small"
        mode="multiple"
        style={{ width: "100%", marginTop: 6 }}
        placeholder="选择"
        value={cond.values as string[]}
        onChange={(v) => onChange({ ...cond, values: v })}
        options={(data?.ok ? data.values : []).map((v) => ({ value: v, label: String(v) }))}
        maxTagCount="responsive"
      />
    </div>
  );
}

function PropsColumn({
  draft,
  ds,
  set,
  changeType,
  metrics,
}: {
  draft: Draft;
  ds: Dataset | undefined;
  set: (p: Partial<Draft>) => void;
  changeType: (t: ChartType) => void;
  metrics: { metric_uuid: string; name: string; data_type: DataType }[];
}) {
  const cs = draft.cardStyle;
  const setCs = (patch: Partial<CardStyle>) => {
    const next = { ...cs, ...patch };
    for (const k of Object.keys(next) as (keyof CardStyle)[]) if (next[k] === undefined) delete next[k];
    set({ cardStyle: next });
  };
  const opt = draft.options;
  const setOpt = (patch: Partial<Draft["options"]>) => set({ options: { ...opt, ...patch } });
  const plot = draft.type !== "Kpi" && draft.type !== "Table";
  return (
    <section>
      <div className="rp-sec-title">图表类型</div>
      <div className="rp-types">
        {CHART_TYPES.map((t) => (
          <Tooltip key={t.type} title={t.use}>
            <button type="button" className="rp-type" aria-pressed={draft.type === t.type} onClick={() => changeType(t.type)}>
              <Icon name={TYPE_ICON[t.type]} size={18} />
              {t.label}
            </button>
          </Tooltip>
        ))}
      </div>
      <div className="rp-sec-title" style={{ marginTop: 18 }}>标题</div>
      <div className="rp-props">
        <span className="k">文字</span>
        <Input size="small" value={draft.title} placeholder="自动" onChange={(e) => set({ title: e.target.value })} />
        <span className="k">显示</span>
        <Switch size="small" checked={cs.show !== false} onChange={(v) => setCs({ show: v ? undefined : false })} />
        <span className="k">字号</span>
        <Select size="small" allowClear placeholder="跟随看板" value={cs.size} onChange={(v) => setCs({ size: v })} options={[12, 13, 14, 15, 16, 18, 20].map((v) => ({ value: v, label: `${v} px` }))} />
        <span className="k">颜色</span>
        <Swatches colors={TEXT_SWATCHES} value={cs.color} onChange={(v) => setCs({ color: v })} allowInherit />
        <span className="k">对齐</span>
        <Seg value={cs.align ?? "inherit"} options={[["inherit", "跟随看板"], ["left", "靠左"], ["center", "居中"]]} onChange={(v) => setCs({ align: v === "inherit" ? undefined : (v as "left" | "center") })} />
      </div>
      <div className="rp-sec-title" style={{ marginTop: 18 }}>卡片</div>
      <div className="rp-props">
        <span className="k">背景</span>
        <Swatches colors={BG_SWATCHES} value={cs.bg} onChange={(v) => setCs({ bg: v })} allowInherit />
        <span className="k">高度</span>
        <InputNumber size="small" min={80} max={1200} step={10} value={draft.height} onChange={(v) => v && set({ height: v })} />
      </div>
      {plot && (
        <>
          <div className="rp-sec-title" style={{ marginTop: 18 }}>显示选项</div>
          <div className="rp-props">
            <span className="k">图例</span>
            <Seg value={opt.legend ?? "top"} options={[["top", "顶部"], ["bottom", "底部"], ["none", "隐藏"]]} onChange={(v) => setOpt({ legend: v })} />
            {(draft.type === "Area" || draft.type === "Column") && (
              <>
                <span className="k">堆叠</span>
                <Switch size="small" checked={!!opt.stack} onChange={(v) => setOpt({ stack: v })} />
              </>
            )}
          </div>
        </>
      )}
      {draft.type === "Kpi" && (
        <>
          <div className="rp-sec-title" style={{ marginTop: 18 }}>指标卡</div>
          <div className="rp-props">
            <span className="k">对比</span>
            <Seg value={opt.compare ?? "none"} options={[["none", "无"], ["yoy", "同比"], ["pop", "环比"]]} onChange={(v) => setOpt({ compare: v === "none" ? null : (v as "yoy" | "pop") })} />
            <span className="k">迷你趋势</span>
            <Switch size="small" checked={!!opt.spark} onChange={(v) => setOpt({ spark: v })} />
            <span className="k">上升显示为红色</span>
            <Switch size="small" checked={!!opt.upBad} onChange={(v) => setOpt({ upBad: v })} />
          </div>
        </>
      )}
      {(draft.type === "Line" || draft.type === "Kpi") && metrics[0] && (
        <RefLineProps type={metrics[0].data_type} value={opt.refs ?? []} onChange={(refs) => setOpt({ refs: refs.length ? refs : undefined })} />
      )}
      {metrics.length > 0 && (
        <>
          <div className="rp-sec-title" style={{ marginTop: 18 }}>数值格式</div>
          <MetricFormats metrics={metrics} props={draft.metricProps} onChange={(p) => set({ metricProps: p })} />
        </>
      )}
    </section>
  );
}

const REF_UNIT: Record<DataType, [number, string]> = {
  integer: [1, ""],
  decimal: [1, ""],
  percent: [0.01, "%"],
  bytes: [1024 ** 3, "GB"],
};

function RefLineProps({ type, value, onChange }: { type: DataType; value: RefLine[]; onChange: (v: RefLine[]) => void }) {
  const [scale, unit] = REF_UNIT[type];
  const put = (i: number, patch: Partial<RefLine>) => onChange(value.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <>
      <div className="rp-sec-title" style={{ marginTop: 18 }}>参考线</div>
      {value.map((r, i) => (
        <div key={i} className="rp-row" style={{ marginBottom: 6 }}>
          <InputNumber
            size="small"
            style={{ width: 96 }}
            aria-label="参考线的值"
            suffix={unit || undefined}
            value={Number((r.value / scale).toFixed(6))}
            onChange={(v) => v !== null && put(i, { value: Number((v * scale).toPrecision(12)) })}
          />
          <Input size="small" maxLength={30} aria-label="参考线的名称" value={r.label} onChange={(e) => put(i, { label: e.target.value })} />
          <Button size="small" type="text" icon={<Icon name="x" size={13} />} aria-label="移除" onClick={() => onChange(value.filter((_, j) => j !== i))} />
        </div>
      ))}
      {value.length < 3 && (
        <Button size="small" type="link" style={{ padding: 0 }} onClick={() => onChange([...value, { value: type === "percent" ? 0.8 : scale, label: "参考线" }])}>
          ＋ 添加参考线
        </Button>
      )}
    </>
  );
}
