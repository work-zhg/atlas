"use client";

/**
 * 看板编辑（概要设计 §7.1、§7.2）：所见即所得。12 栏排版，按顺序往下排；拖卡片标题换位置，拖右下角调宽度
 * （按栏吸附）和高度，拖的时候图就按新大小重画；画布可以缩放看全貌。右边是属性面板：点空白处改看板、
 * 点卡片改卡片、点筛选器后面的齿轮改筛选器。
 *
 * ★ 整份一起存（带版本号）：两人同时改，后保存的收到冲突，不会悄悄覆盖。
 * ★ 加图、改图去图表编辑器；没保存的排版先存一下再去。
 */
import { useQueryClient } from "@tanstack/react-query";
import {
  App,
  Button,
  Checkbox,
  Divider,
  Dropdown,
  Input,
  InputNumber,
  Result,
  Select,
  Spin,
  Switch,
  Tooltip,
} from "antd";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";

import { ChartCard } from "@/components/ChartCard";
import { errorText } from "@/components/common";
import { FilterBar, useFieldValues, valueSource, type FilterValues } from "@/components/FilterBar";
import { Icon } from "@/components/Icon";
import { BG_SWATCHES, CANVAS_SWATCHES, Seg, Swatches, TEXT_SWATCHES } from "@/components/StyleControls";
import { api, ApiError } from "@/lib/api";
import { useDashboard, useTimePresets } from "@/lib/hooks";
import type { BoardFilter, BoardStyle, CardStyle, Chart, Dashboard } from "@/lib/types";

interface Draft {
  name: string;
  group: string;
  description: string;
  published: boolean;
  style: BoardStyle;
  charts: Chart[];
  filters: DraftFilter[];
}

/** 还没存过的筛选器：先给一个临时 id 用来选中、关联，存的时候不带 id（服务端分配） */
type DraftFilter = BoardFilter & { unsaved?: boolean };

type Sel = { kind: "board" } | { kind: "card"; id: string } | { kind: "filter"; id: string };

function draftOf(b: Dashboard): Draft {
  return {
    name: b.name,
    group: b.group ?? "",
    description: b.description ?? "",
    published: b.status === "published",
    style: { ...b.style },
    charts: b.charts.map((c) => ({ ...c })),
    filters: b.filters.map((f) => ({ ...f, props: { ...f.props }, links: { ...f.links } })),
  };
}

export default function EditDashboardPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { data: board, error, isLoading } = useDashboard(id);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [sel, setSel] = useState<Sel>({ kind: "board" });
  const [zoom, setZoom] = useState(1);
  const [saving, setSaving] = useState(false);
  const [dragId, setDragId] = useState<string | null>(null);
  const [overId, setOverId] = useState<string | null>(null);
  const gridRef = useRef<HTMLDivElement>(null);
  const allFields = useFieldsOf(board);

  useEffect(() => {
    if (board && !draft) setDraft(draftOf(board));
  }, [board, draft]);

  const edit = (fn: (d: Draft) => Draft) => {
    setDraft((d) => (d ? fn(d) : d));
    setDirty(true);
  };

  const view: Pick<Dashboard, "filters" | "charts" | "datasets"> | null = useMemo(
    () => (draft && board ? { filters: draft.filters, charts: draft.charts, datasets: board.datasets } : null),
    [draft, board],
  );

  if (isLoading || (board && !draft)) return <Spin style={{ display: "block", marginTop: 120 }} />;
  if (error || !board || !draft || !view) return <Result status="404" title="看板不存在" subTitle={errorText(error)} />;
  if (!board.editable) return <Result status="403" title="你不能改这个看板" subTitle="只有看板的主人和报表管理员能改；可以复制一份再改" />;

  /** 存：整份替换，带版本号；发布开关变了再调一次发布 */
  const save = async (): Promise<Dashboard | null> => {
    setSaving(true);
    try {
      let saved = await api.put<Dashboard>(`/dashboards/${board.dashboard_uuid}`, {
        name: draft.name,
        group: draft.group || null,
        description: draft.description || null,
        style: draft.style,
        charts: draft.charts.map((c) => ({
          chart_uuid: c.chart_uuid,
          title: c.title,
          query: c.query,
          view: c.view,
          width: c.width,
          height: c.height,
          card_style: c.card_style,
        })),
        filters: draft.filters.map((f) => ({
          filter_uuid: f.unsaved ? null : f.filter_uuid,
          kind: f.kind,
          title: f.title,
          field_code: f.field_code,
          props: f.props,
          links: f.links,
        })),
        version: board.version,
      });
      if (draft.published !== (saved.status === "published")) {
        saved = await api.post<Dashboard>(`/dashboards/${board.dashboard_uuid}/publish`, {
          published: draft.published,
          version: saved.version,
        });
      }
      qc.setQueryData(["dashboard", board.dashboard_uuid], saved);
      await qc.invalidateQueries({ queryKey: ["dashboards"] });
      setDirty(false);
      return saved;
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") {
        message.error("这个看板刚被别人改过：刷新后再改（你这次的改动没存上）");
      } else message.error(errorText(e));
      return null;
    } finally {
      setSaving(false);
    }
  };

  const goEditor = async (chart: string) => {
    if (dirty && !(await save())) return;
    router.push(`/editor/${board.dashboard_uuid}/${chart}`);
  };

  const done = async () => {
    if (!dirty || (await save())) {
      message.success("已保存");
      router.push(`/dashboards/${board.dashboard_uuid}`);
    }
  };

  const defaults: FilterValues = Object.fromEntries(
    draft.filters.map((f) => [f.filter_uuid, f.props.default ?? (f.kind === "time" ? "all" : [])]),
  );

  // ── 排版：拖标题换位、拖右下角调大小

  const move = (from: string, to: string) =>
    edit((d) => {
      const list = [...d.charts];
      const i = list.findIndex((c) => c.chart_uuid === from);
      const j = list.findIndex((c) => c.chart_uuid === to);
      if (i < 0 || j < 0 || i === j) return d;
      const [item] = list.splice(i, 1);
      list.splice(j, 0, item!);
      return { ...d, charts: list };
    });

  const startResize = (e: RPointerEvent, chart: Chart) => {
    e.preventDefault();
    e.stopPropagation();
    const grid = gridRef.current;
    if (!grid) return;
    const col = grid.clientWidth / 12 / zoom;
    const x0 = e.clientX;
    const y0 = e.clientY;
    const w0 = chart.width;
    const h0 = chart.height;
    const onMove = (ev: PointerEvent) => {
      const w = Math.max(1, Math.min(12, Math.round(w0 + (ev.clientX - x0) / zoom / col)));
      const h = Math.max(80, Math.min(1200, Math.round(h0 + (ev.clientY - y0) / zoom)));
      edit((d) => ({
        ...d,
        charts: d.charts.map((c) => (c.chart_uuid === chart.chart_uuid ? { ...c, width: w, height: h } : c)),
      }));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  // ── 筛选器

  const addFilter = (kind: "time" | "dimension", arg: string) => {
    const fid = `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
    const field = allFields.find((f) => f.code === arg);
    const f: BoardFilter =
      kind === "time"
        ? { filter_uuid: fid, kind, title: arg === "day" ? "日期" : "时间", field_code: null, props: { grain: arg as "day" | "month", default: arg === "day" ? "l14" : "ytd" }, links: {} }
        : { filter_uuid: fid, kind, title: field?.label ?? arg, field_code: arg, props: { mode: "multi", allow_all: true, default: [] }, links: {} };
    edit((d) => ({ ...d, filters: [...d.filters, { ...f, unsaved: true }] }));
    setSel({ kind: "filter", id: fid });
  };

  const gap = draft.style.gap ?? 14;
  return (
    <div style={{ display: "flex", height: "100%" }}>
      <div style={{ flex: 1, minWidth: 0, overflow: "auto", background: draft.style.bg ?? "var(--bg)" }} onClick={() => setSel({ kind: "board" })}>
        <div className="rp-page" style={{ maxWidth: 1440 }} onClick={(e) => e.stopPropagation()}>
          <div className="rp-row" style={{ marginBottom: 12, gap: 12 }}>
            <span className="rp-row" style={{ color: "var(--primary-text)", fontWeight: 600 }}>
              <Icon name="pencil" size={15} />
              正在编辑
            </span>
            <Input
              value={draft.name}
              onChange={(e) => edit((d) => ({ ...d, name: e.target.value }))}
              style={{ width: 260 }}
              maxLength={100}
            />
            <Input
              value={draft.group}
              onChange={(e) => edit((d) => ({ ...d, group: e.target.value }))}
              placeholder="分组"
              style={{ width: 120 }}
              maxLength={50}
            />
            <Switch checked={draft.published} onChange={(v) => edit((d) => ({ ...d, published: v }))} />
            <span className="rp-sm">{draft.published ? "已发布" : "草稿"}</span>
            <span className="rp-grow" />
            <Seg
              value={zoom}
              options={[
                [0.6, "60%"],
                [0.8, "80%"],
                [1, "100%"],
              ]}
              onChange={setZoom}
            />
            <Button onClick={() => router.push(`/dashboards/${board.dashboard_uuid}`)}>{dirty ? "不保存，退出" : "退出编辑"}</Button>
            <Button type="primary" icon={<Icon name="check" size={14} />} loading={saving} onClick={done}>
              保存
            </Button>
          </div>
          <div onClick={() => setSel({ kind: "board" })}>
            <FilterBar
              board={view}
              values={defaults}
              onChange={(v) =>
                edit((d) => ({
                  ...d,
                  filters: d.filters.map((f) => ({ ...f, props: { ...f.props, default: v[f.filter_uuid] } })),
                }))
              }
              after={(f) => (
                <>
                  {draft.filters.find((x) => x.filter_uuid === f.filter_uuid)?.unsaved && (
                    <span className="rp-xs rp-muted">保存后对图生效</span>
                  )}
                  <Tooltip title="筛选器属性">
                    <Button
                      size="small"
                      type={sel.kind === "filter" && sel.id === f.filter_uuid ? "primary" : "text"}
                      icon={<Icon name="settings" size={13} />}
                      onClick={(e) => {
                        e.stopPropagation();
                        setSel({ kind: "filter", id: f.filter_uuid });
                      }}
                    />
                  </Tooltip>
                </>
              )}
              extra={
                <Dropdown
                  trigger={["click"]}
                  menu={{
                    items: [
                      { key: "time:month", label: "时间（按月的数据）" },
                      { key: "time:day", label: "时间（按日的数据）" },
                      ...(allFields.length ? [{ type: "divider" as const }] : []),
                      ...allFields.map((f) => ({ key: `dimension:${f.code}`, label: `${f.label}（${f.code}）` })),
                    ],
                    onClick: ({ key }) => {
                      const [kind, arg] = key.split(":") as ["time" | "dimension", string];
                      addFilter(kind, arg);
                    },
                  }}
                >
                  <Button type="text" icon={<Icon name="plus" size={14} />}>
                    添加筛选器
                  </Button>
                </Dropdown>
              }
              right={<span className="rp-xs rp-muted">这里选的是打开看板时的默认值</span>}
            />
          </div>
          <div style={{ transform: zoom === 1 ? undefined : `scale(${zoom})`, transformOrigin: "top left", width: `${100 / zoom}%` }}>
            <div className="rp-grid" style={{ gap }} ref={gridRef}>
              {draft.charts.map((c) => (
                <ChartCard
                  key={c.chart_uuid}
                  dashboard={board.dashboard_uuid}
                  chart={c}
                  board={draft.style}
                  filters={defaults}
                  nonce={0}
                  style={{ gridColumn: `span ${c.width}`, cursor: "default" }}
                  data-editing="1"
                  data-sel={sel.kind === "card" && sel.id === c.chart_uuid ? "1" : undefined}
                  data-drag-over={overId === c.chart_uuid && dragId !== c.chart_uuid ? "1" : undefined}
                  head={
                    <span
                      className="rp-drag"
                      draggable
                      title="拖动换位置"
                      onDragStart={(e) => {
                        setDragId(c.chart_uuid);
                        e.dataTransfer.effectAllowed = "move";
                      }}
                      onDragEnd={() => {
                        setDragId(null);
                        setOverId(null);
                      }}
                    >
                      <Icon name="drag" size={14} />
                    </span>
                  }
                  actions={
                    <>
                      <Tooltip title="编辑图表">
                        <Button size="small" type="text" icon={<Icon name="pencil" size={13} />} onClick={() => void goEditor(c.chart_uuid)} />
                      </Tooltip>
                      <Tooltip title="从看板删掉">
                        <Button
                          size="small"
                          type="text"
                          icon={<Icon name="trash" size={13} />}
                          onClick={() => edit((d) => ({ ...d, charts: d.charts.filter((x) => x.chart_uuid !== c.chart_uuid) }))}
                        />
                      </Tooltip>
                    </>
                  }
                >
                  <div
                    style={{ position: "absolute", inset: 0, zIndex: 0 }}
                    onClick={(e) => {
                      e.stopPropagation();
                      setSel({ kind: "card", id: c.chart_uuid });
                    }}
                    onDragOver={(e) => {
                      if (!dragId) return;
                      e.preventDefault();
                      setOverId(c.chart_uuid);
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      if (dragId) move(dragId, c.chart_uuid);
                      setDragId(null);
                      setOverId(null);
                    }}
                  />
                  <span className="rp-resize" title="拖动调宽度和高度" onPointerDown={(e) => startResize(e, c)} style={{ zIndex: 2 }} />
                </ChartCard>
              ))}
              <button
                type="button"
                className="rp-panel"
                style={{ gridColumn: "span 4", minHeight: 140, border: "1px dashed var(--line-2)", cursor: "pointer", color: "var(--fg-2)", font: "inherit" }}
                onClick={() => void goEditor("new")}
              >
                <Icon name="plus" size={18} />
                <div>加一张图</div>
              </button>
            </div>
          </div>
        </div>
      </div>
      <aside
        style={{ width: 320, flex: "none", borderLeft: "1px solid var(--line)", background: "var(--bg-1)", overflow: "auto", padding: "16px 16px 32px" }}
      >
        {sel.kind === "board" && <BoardProps draft={draft} edit={edit} />}
        {sel.kind === "card" && (
          <CardProps
            chart={draft.charts.find((c) => c.chart_uuid === sel.id)}
            onChange={(patch) =>
              edit((d) => ({ ...d, charts: d.charts.map((c) => (c.chart_uuid === sel.id ? { ...c, ...patch } : c)) }))
            }
            onEdit={() => void goEditor(sel.id)}
          />
        )}
        {sel.kind === "filter" && (
          <FilterProps
            board={board}
            filter={draft.filters.find((f) => f.filter_uuid === sel.id)}
            charts={draft.charts}
            onChange={(patch) =>
              edit((d) => ({ ...d, filters: d.filters.map((f) => (f.filter_uuid === sel.id ? { ...f, ...patch } : f)) }))
            }
            onRemove={() => {
              edit((d) => ({ ...d, filters: d.filters.filter((f) => f.filter_uuid !== sel.id) }));
              setSel({ kind: "board" });
            }}
          />
        )}
      </aside>
    </div>
  );
}

/** 看板上所有数据集的维度字段（按编码合并）：添加维度筛选器时选 */
function useFieldsOf(board: Dashboard | undefined): { code: string; label: string }[] {
  return useMemo(() => {
    const m = new Map<string, string>();
    for (const ds of Object.values(board?.datasets ?? {})) {
      for (const f of ds.fields) if (f.kind === "dimension" && !m.has(f.code)) m.set(f.code, f.label);
    }
    return [...m.entries()].map(([code, label]) => ({ code, label }));
  }, [board?.datasets]);
}

function Props({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <>
      <div style={{ fontWeight: 650, fontSize: 15 }}>{title}</div>
      {sub && <div className="rp-xs rp-muted" style={{ marginBottom: 12 }}>{sub}</div>}
      {children}
    </>
  );
}

function BoardProps({ draft, edit }: { draft: Draft; edit: (fn: (d: Draft) => Draft) => void }) {
  const s = draft.style;
  const set = (patch: Partial<BoardStyle>) => edit((d) => ({ ...d, style: { ...d.style, ...patch } }));
  return (
    <Props title="看板属性" sub="对所有卡片生效；单张卡片可以在自己的属性里另改">
      <Divider plain orientation="left" style={{ fontSize: 12 }}>画布</Divider>
      <div className="rp-props">
        <span className="k">背景</span>
        <Swatches colors={CANVAS_SWATCHES} value={s.bg ?? "#f6f7f9"} onChange={(v) => set({ bg: v })} />
        <span className="k">卡片间距</span>
        <Seg value={s.gap ?? 14} options={[[8, "紧"], [14, "标准"], [20, "松"], [28, "很松"]]} onChange={(v) => set({ gap: v })} />
        <span className="k">说明</span>
        <Input.TextArea rows={2} value={draft.description} maxLength={500} onChange={(e) => edit((d) => ({ ...d, description: e.target.value }))} />
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>卡片</Divider>
      <div className="rp-props">
        <span className="k">背景</span>
        <Swatches colors={BG_SWATCHES} value={s.cardBg ?? "#ffffff"} onChange={(v) => set({ cardBg: v })} />
        <span className="k">圆角</span>
        <Seg value={s.radius ?? 12} options={[[0, "直角"], [6, "小"], [12, "中"], [18, "大"]]} onChange={(v) => set({ radius: v })} />
        <span className="k">边框</span>
        <Switch size="small" checked={s.border !== false} onChange={(v) => set({ border: v })} />
        <span className="k">阴影</span>
        <Switch size="small" checked={!!s.shadow} onChange={(v) => set({ shadow: v })} />
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>卡片标题</Divider>
      <div className="rp-props">
        <span className="k">字号</span>
        <Select size="small" value={s.titleSize ?? 14} onChange={(v) => set({ titleSize: v })} options={[12, 13, 14, 15, 16, 18].map((v) => ({ value: v, label: `${v} px` }))} />
        <span className="k">粗细</span>
        <Seg value={s.titleWeight ?? 600} options={[[400, "常规"], [600, "中粗"], [700, "粗"]]} onChange={(v) => set({ titleWeight: v })} />
        <span className="k">颜色</span>
        <Swatches colors={TEXT_SWATCHES} value={s.titleColor ?? "#0f172a"} onChange={(v) => set({ titleColor: v })} />
        <span className="k">对齐</span>
        <Seg value={s.titleAlign ?? "left"} options={[["left", "靠左"], ["center", "居中"]]} onChange={(v) => set({ titleAlign: v })} />
      </div>
    </Props>
  );
}

function CardProps({
  chart,
  onChange,
  onEdit,
}: {
  chart: Chart | undefined;
  onChange: (patch: Partial<Chart>) => void;
  onEdit: () => void;
}) {
  if (!chart) return null;
  const cs: CardStyle = chart.card_style ?? {};
  const setStyle = (patch: Partial<CardStyle>) => {
    const next = { ...cs, ...patch };
    for (const k of Object.keys(next) as (keyof CardStyle)[]) if (next[k] === undefined) delete next[k];
    onChange({ card_style: Object.keys(next).length ? next : null });
  };
  return (
    <Props title="卡片属性" sub="不设就跟随看板；这几项在图表编辑器里也能改，是同一份">
      <div className="rp-props" style={{ marginTop: 8 }}>
        <span className="k">标题</span>
        <Input size="small" value={chart.title} onChange={(e) => onChange({ title: e.target.value })} />
        <span className="k">显示标题</span>
        <Switch size="small" checked={cs.show !== false} onChange={(v) => setStyle({ show: v ? undefined : false })} />
        <span className="k">字号</span>
        <Select
          size="small"
          allowClear
          placeholder="跟随看板"
          value={cs.size}
          onChange={(v) => setStyle({ size: v })}
          options={[12, 13, 14, 15, 16, 18, 20].map((v) => ({ value: v, label: `${v} px` }))}
        />
        <span className="k">颜色</span>
        <Swatches colors={TEXT_SWATCHES} value={cs.color} onChange={(v) => setStyle({ color: v })} allowInherit />
        <span className="k">背景</span>
        <Swatches colors={BG_SWATCHES} value={cs.bg} onChange={(v) => setStyle({ bg: v })} allowInherit />
        <span className="k">宽度</span>
        <span className="rp-row">
          <InputNumber size="small" min={1} max={12} value={chart.width} onChange={(v) => v && onChange({ width: v })} />
          <span className="rp-xs rp-muted">/ 12 栏</span>
        </span>
        <span className="k">高度</span>
        <span className="rp-row">
          <InputNumber size="small" min={80} max={1200} step={10} value={chart.height} onChange={(v) => v && onChange({ height: v })} />
          <span className="rp-xs rp-muted">px（图表区）</span>
        </span>
      </div>
      <Button block style={{ marginTop: 16 }} icon={<Icon name="pencil" size={14} />} onClick={onEdit}>
        编辑图表（取数、形式、格式）
      </Button>
    </Props>
  );
}

function FilterProps({
  board,
  filter,
  charts,
  onChange,
  onRemove,
}: {
  board: Dashboard;
  filter: BoardFilter | undefined;
  charts: Chart[];
  onChange: (patch: Partial<BoardFilter>) => void;
  onRemove: () => void;
}) {
  const { data: presets } = useTimePresets();
  const source = filter ? valueSource({ charts, datasets: board.datasets }, filter.field_code) : null;
  const { data: vals } = useFieldValues(filter?.kind === "dimension" ? source : null, filter?.field_code ?? null);
  if (!filter) return null;
  const p = filter.props;
  const setProps = (patch: Partial<BoardFilter["props"]>) => onChange({ props: { ...p, ...patch } });
  const grain = p.grain ?? "month";
  const list = presets?.[grain] ?? [];
  const options = (vals?.values ?? []).map(String);
  return (
    <Props title="筛选器属性" sub={filter.kind === "time" ? "时间：作用在每张图所用数据集的时间字段上" : "维度：默认按字段编码自动关联"}>
      <div className="rp-props" style={{ marginTop: 8 }}>
        <span className="k">标题</span>
        <Input size="small" value={filter.title} onChange={(e) => onChange({ title: e.target.value })} />
        {filter.kind === "time" ? (
          <>
            <span className="k">粒度</span>
            <Seg value={grain} options={[["month", "按月"], ["day", "按日"]]} onChange={(v) => setProps({ grain: v, default: v === "day" ? "l14" : "ytd", presets: undefined })} />
            <span className="k">常用范围</span>
            <Checkbox.Group
              value={p.presets?.length ? p.presets : list.map((x) => x.id)}
              onChange={(v) => setProps({ presets: v as string[] })}
              options={list.map((x) => ({ value: x.id, label: x.label }))}
            />
            <span className="k">默认值</span>
            <Select size="small" value={(p.default as string) ?? "all"} onChange={(v) => setProps({ default: v })} options={list.map((x) => ({ value: x.id, label: x.label }))} />
          </>
        ) : (
          <>
            <span className="k">字段</span>
            <span className="rp-mono">{filter.field_code}</span>
            <span className="k">选择方式</span>
            <Seg value={p.mode ?? "multi"} options={[["multi", "多选"], ["single", "单选"]]} onChange={(v) => setProps({ mode: v })} />
            <span className="k">能选全部</span>
            <Switch size="small" checked={p.allow_all !== false} onChange={(v) => setProps({ allow_all: v })} />
            <span className="k">可选项</span>
            <Select
              size="small"
              mode="multiple"
              allowClear
              placeholder="全部取值"
              value={p.options ?? []}
              onChange={(v) => setProps({ options: v.length ? v : undefined })}
              options={options.map((v) => ({ value: v, label: v }))}
              maxTagCount="responsive"
            />
            <span className="k">默认值</span>
            <Select
              size="small"
              mode={p.mode === "single" ? undefined : "multiple"}
              allowClear
              placeholder="全部"
              value={(p.default as string[] | undefined) ?? []}
              onChange={(v) => setProps({ default: Array.isArray(v) ? v : v ? [v] : [] })}
              options={(p.options?.length ? p.options : options).map((v) => ({ value: v, label: v }))}
              maxTagCount="responsive"
            />
          </>
        )}
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>关联的卡片</Divider>
      <div className="rp-xs rp-muted" style={{ marginBottom: 8 }}>
        默认自动关联；两个数据集的字段编码不一样时换一个字段，不想跟着筛就选「不关联」。
      </div>
      {charts.map((c) => {
        const ds = board.datasets[c.query.dataset];
        const linked = c.chart_uuid in filter.links;
        const target = filter.links[c.chart_uuid];
        const candidates = (ds?.fields ?? []).filter((f) => (filter.kind === "time" ? f.kind === "time" : f.kind === "dimension"));
        const auto =
          filter.kind === "time"
            ? ds?.time_field && (ds.time_grain ?? "month") === grain
              ? `自动（${ds.fields.find((f) => f.code === ds.time_field)?.label}）`
              : "自动（粒度不同，不受影响）"
            : ds?.fields.some((f) => f.code === filter.field_code)
              ? `自动（${ds.fields.find((f) => f.code === filter.field_code)?.label}）`
              : "自动（没有这个字段，不受影响）";
        return (
          <div key={c.chart_uuid} className="rp-row" style={{ marginBottom: 6 }}>
            <span className="rp-sm rp-grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={c.title}>
              {c.title || "（无标题）"}
            </span>
            <Select
              size="small"
              style={{ width: 150 }}
              value={!linked ? "__auto" : target === null ? "__none" : target}
              onChange={(v) => {
                const links = { ...filter.links };
                if (v === "__auto") delete links[c.chart_uuid];
                else links[c.chart_uuid] = v === "__none" ? null : v;
                onChange({ links });
              }}
              options={[
                { value: "__auto", label: auto },
                ...candidates.map((f) => ({ value: f.code, label: f.label })),
                { value: "__none", label: "不关联" },
              ]}
            />
          </div>
        );
      })}
      <Button danger block style={{ marginTop: 16 }} icon={<Icon name="trash" size={14} />} onClick={onRemove}>
        删除这个筛选器
      </Button>
    </Props>
  );
}
