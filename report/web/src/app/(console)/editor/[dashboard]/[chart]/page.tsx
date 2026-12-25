"use client";

/**
 * 图表编辑器（概要设计 §6）：从左到右四栏，按「从哪取数 → 取什么 → 长什么样 → 怎么调」排。
 *
 *   ① 数据集、字段   选数据集；列出能用的维度和指标，能搜；字段可以拖到第二栏的位置里
 *   ② 维度与数值     这种图要放的位置，每个位置一个下拉框；下面是只作用于这张图的筛选、排序和条数
 *   ③ 预览           只有图，按看板当前的筛选取数，样子和放到看板上一样
 *   ④ 类型和属性     12 种形式；标题、卡片背景、图例、每个指标在这张图里的格式、显示选项
 *
 * ★ 存的是结构化定义，不是 SQL；只能用自己能看的数据集（服务端再核对一次）。
 * ★ 换形式时放不下的字段先收着，换回来时自动放回去。
 */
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
import { useDashboard, useDataset, useDatasets } from "@/lib/hooks";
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
  dataset: string | null;
  type: ChartType;
  slots: SlotValues;
  grains: Record<string, Grain>;
  pool: { dims: string[]; metrics: string[] };
  filters: Condition[];
  sort: { by: string; dir: "asc" | "desc" } | null;
  limit: number;
  /** 只看值最高的几条线、几个分类（指标库的数据集） */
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

/** 选数据集的下拉框：只列能看数据的，一次 50 个，多了靠搜索 */
const READABLE = { readable: "yes", size: 50 } as const;

const GRAIN_TEXT: Record<Grain, string> = { day: "按日", week: "按周", month: "按月", quarter: "按季", year: "按年" };

function draftOf(chart: Chart | undefined, dataset: string | null): Draft {
  if (!chart) {
    return {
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
      // 指标库的一格多宽按看多久自动定，没有粒度可选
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
  // 从数据集详情「用它出图」进来时带 ?dataset=，新图预先选好这个数据集
  const preset = useSearchParams().get("dataset");
  const router = useRouter();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { data: board, error } = useDashboard(params.dashboard);
  const { data: readable } = useDatasets(READABLE, isNew);
  const { data: presetDs, isLoading: presetLoading } = useDataset(isNew ? (preset ?? undefined) : undefined);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);
  const { data: ds } = useDataset(draft?.dataset ?? undefined);
  useEffect(preloadCharts, []);

  useEffect(() => {
    if (!board || draft) return;
    const chart = board.charts.find((c) => c.chart_uuid === params.chart);
    if (!isNew && !chart) return;
    if (isNew && (!readable || presetLoading)) return;
    // 带进来的那个看不了（没有权限、已删）就用第一个能看的；一个都没有也要能打开编辑器
    const first = presetDs?.readable ? presetDs.dataset_uuid : (readable?.items[0]?.dataset_uuid ?? null);
    setDraft(draftOf(chart, chart?.query.dataset ?? first));
  }, [board, draft, isNew, params.chart, presetDs, presetLoading, readable]);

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

  if (error) return <Result status="404" title="看板不存在" subTitle={errorText(error)} />;
  if (!board || !draft) return <Spin style={{ display: "block", margin: "120px auto" }} />;
  if (!board.editable) return <Result status="403" title="你不能改这个看板的图" />;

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
      message.warning(missing ?? "先选数据集");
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
        version: board.version,
      };
      if (isNew) await api.post(`/dashboards/${board.dashboard_uuid}/charts`, body);
      else await api.put(`/dashboards/${board.dashboard_uuid}/charts/${params.chart}`, body);
      await qc.invalidateQueries({ queryKey: ["dashboard", board.dashboard_uuid] });
      message.success(`已存到「${board.name}」`);
      router.push(`/dashboards/${board.dashboard_uuid}/edit`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") message.error("看板刚被别人改过：回到看板刷新后再改");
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
                <FailureView failure={out.failure} />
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

// ── ① 数据集、字段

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
  // 正在用的那个不在这一页候选里也要列出来，不然下拉框只显示编号
  const current = ds && !candidates.some((d) => d.dataset_uuid === ds.dataset_uuid) ? [ds] : [];
  for (const d of [...current, ...candidates]) {
    const g = d.conn_name ?? "分析库";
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
        placeholder="选一个能看的数据集"
        filterOption={false}
        onSearch={setTyped}
        loading={isFetching}
        notFoundContent={dsQ ? "没有匹配的数据集" : "还没有你能看的数据集"}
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
      <Input size="small" allowClear placeholder="搜字段、指标" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="rp-sec-title">维度</div>
      {dims.map((f) => (
        <div
          key={f.code}
          className="rp-field-item"
          draggable={!f.missing}
          data-lost={f.missing ? "1" : undefined}
          onDragStart={(e) => drag(e, "dim", f.code)}
          title={f.missing ? "字段已变：在分析库里找不到了" : `${f.code} · 拖到中间的位置`}
        >
          <FieldType kind={f.kind} />
          {f.label}
          {f.kind === "time" && ds?.source === "table" && <span className="t">{ds.time_grain === "day" ? "按日" : "按月"}</span>}
          {f.missing && <span className="t rp-bad">字段已变</span>}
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
              <span className={`t ${lost ? "rp-bad" : ""}`}>{lost ? "字段已变" : TYPE_TEXT[m.data_type]}</span>
            </div>
          </Tooltip>
        );
      })}
    </section>
  );
}

// ── ② 维度与数值、筛选、排序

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
                /* 不是字段 */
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
            { value: `${c.value}:desc`, label: `${c.label} 从大到小` },
            { value: `${c.value}:asc`, label: `${c.label} 从小到大` },
          ]),
        ]}
      />
      {/* 指标库按时间画的，有几行看范围多长，不由人定 */}
      {!(ds?.source === "promql" && parts.dims.some((c) => c === ds.time_field)) && (
        <div className="rp-row" style={{ marginTop: 8 }}>
          <span className="rp-sm">最多取</span>
          <InputNumber size="small" min={1} max={5000} value={draft.limit} onChange={(v) => v && set({ limit: v })} />
          <span className="rp-sm">行</span>
        </div>
      )}
      {ds?.source === "promql" && (
        <div className="rp-row" style={{ marginTop: 8 }}>
          <span className="rp-sm">只看最高的</span>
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
        placeholder="选取值"
        value={cond.values as string[]}
        onChange={(v) => onChange({ ...cond, values: v })}
        options={(data?.ok ? data.values : []).map((v) => ({ value: v, label: String(v) }))}
        maxTagCount="responsive"
      />
    </div>
  );
}

// ── ④ 类型和属性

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
            <span className="k">上升标红</span>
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

/** 存的是原始的数，填的时候按人习惯的单位：0.9 填 90 %，字节填 GB */
const REF_UNIT: Record<DataType, [number, string]> = {
  integer: [1, ""],
  decimal: [1, ""],
  percent: [0.01, "%"],
  bytes: [1024 ** 3, "GB"],
};

/** 参考线：折线图上一条横线；指标卡的数超过它就变红 */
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
            // 0.07 ÷ 0.01 这样的除法会多出一串小数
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
