"use client";

import { usePathParams } from "@atlas/site";
import { errorText, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import {
  App,
  AutoComplete,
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
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent } from "react";

import { t } from "@/i18n";
import { preloadCharts } from "@/components/ChartBody";
import { ChartCard, isLive } from "@/components/ChartCard";
import { FilterBar, useFieldValues, valueSource, type FilterValues } from "@/components/FilterBar";
import { BG_SWATCHES, CANVAS_SWATCHES, Seg, Swatches, TEXT_SWATCHES } from "@/components/StyleControls";
import { useConfirmPublish } from "@/components/useConfirmPublish";
import { api } from "@/lib/api";
import { takesLatest } from "@/lib/fresh";
import { useDashboardSummary, useDashboardToEdit, useTimePresets } from "@/lib/hooks";
import {
  asDashboard,
  type BoardFilter,
  type BoardStyle,
  type CardStyle,
  type Chart,
  type Dashboard,
  type TimeGrain,
} from "@/lib/types";

const DEFAULT_RANGE: Record<TimeGrain, string> = { month: "ytd", day: "l14", minute: "1h" };

interface Draft {
  version: number;
  name: string;
  group: string;
  description: string;
  published: boolean;
  style: BoardStyle;
  charts: Chart[];
  filters: DraftFilter[];
}

type DraftFilter = BoardFilter & { unsaved?: boolean };

type Sel = { kind: "board" } | { kind: "card"; id: string } | { kind: "filter"; id: string };

function draftOf(b: Dashboard): Draft {
  return {
    version: b.version,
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
  const { id } = usePathParams("/dashboards/[id]/edit");
  const router = useRouter();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const { board, error } = useDashboardToEdit(id);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);
  useEffect(preloadCharts, []);
  const [sel, setSel] = useState<Sel>({ kind: "board" });
  const [saving, setSaving] = useState(false);
  const [dragId, setDragId] = useState<string | null>(null);
  const [overId, setOverId] = useState<string | null>(null);
  const gridRef = useRef<HTMLDivElement>(null);
  const allFields = useFieldsOf(board);
  const confirmPublish = useConfirmPublish();

  useEffect(() => {
    if (board && !error && takesLatest(draft?.version, board.version, dirty)) setDraft(draftOf(board));
  }, [board, dirty, draft, error]);

  const edit = (fn: (d: Draft) => Draft) => {
    setDraft((d) => (d ? fn(d) : d));
    setDirty(true);
  };

  const view: Pick<Dashboard, "filters" | "charts" | "datasets"> | null = useMemo(
    () => (draft && board ? { filters: draft.filters, charts: draft.charts, datasets: board.datasets } : null),
    [draft, board],
  );

  if (!board || !draft || !view) {
    if (!error) return <Spin style={{ display: "block", marginTop: 120 }} />;
    const missing = error instanceof ApiError && error.status === 404;
    return <Result status={missing ? "404" : "error"} title={missing ? t("dashboard.missing") : t("dashboard.loadFailed")} subTitle={errorText(error)} />;
  }
  if (!board.editable) return <Result status="403" title={t("common.noEditAccess")} />;

  const save = async (): Promise<Dashboard | null> => {
    if (draft.published && board.status !== "published" && !(await confirmPublish(board, draft.charts))) return null;
    setSaving(true);
    try {
      let saved = await api.put(`/dashboards/${board.dashboard_uuid}`, {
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
        version: draft.version,
      });
      const version = saved.version;
      setDraft((d) => (d ? { ...d, version } : d));
      if (draft.published !== (saved.status === "published")) {
        saved = await api.post(`/dashboards/${board.dashboard_uuid}/publish`, {
          published: draft.published,
          version: saved.version,
        });
      }
      qc.setQueryData(["dashboard", board.dashboard_uuid], asDashboard(saved));
      await qc.invalidateQueries({ queryKey: ["dashboards"] });
      setDirty(false);
      return asDashboard(saved);
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") {
        message.error(t("dashboard.conflict"));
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
      message.success(t("common.saved"));
      router.push(`/dashboards/${board.dashboard_uuid}`);
    }
  };

  const leave = () => {
    const go = () => router.push(`/dashboards/${board.dashboard_uuid}`);
    if (!dirty) return go();
    modal.confirm({ title: t("editor.confirmDiscard"), okText: t("editor.discard"), okButtonProps: { danger: true }, onOk: go });
  };

  const defaults: FilterValues = Object.fromEntries(
    draft.filters.map((f) => [f.filter_uuid, f.props.default ?? (f.kind === "time" ? "all" : [])]),
  );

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
    const col = grid.clientWidth / 12;
    const x0 = e.clientX;
    const y0 = e.clientY;
    const w0 = chart.width;
    const h0 = chart.height;
    const onMove = (ev: PointerEvent) => {
      const w = Math.max(1, Math.min(12, Math.round(w0 + (ev.clientX - x0) / col)));
      const h = Math.max(80, Math.min(1200, Math.round(h0 + (ev.clientY - y0))));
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

  const addFilter = (kind: "time" | "dimension", arg: string) => {
    const fid = `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
    const field = allFields.find((f) => f.code === arg);
    const f: BoardFilter =
      kind === "time"
        ? { filter_uuid: fid, kind, title: arg === "day" ? t("filter.date") : t("common.time"), field_code: null, props: { grain: arg as TimeGrain, default: DEFAULT_RANGE[arg as TimeGrain] }, links: {} }
        : { filter_uuid: fid, kind, title: field?.label ?? arg, field_code: arg, props: { mode: "multi", allow_all: true, default: [] }, links: {} };
    edit((d) => ({ ...d, filters: [...d.filters, { ...f, unsaved: true }] }));
    setSel({ kind: "filter", id: fid });
  };

  const gap = draft.style.gap ?? 14;
  const hasLive = draft.charts.some((c) => isLive(board, c));
  return (
    <div style={{ display: "flex", height: "100%" }}>
      <div style={{ flex: 1, minWidth: 0, overflow: "auto", background: draft.style.bg ?? "var(--bg)" }} onClick={() => setSel({ kind: "board" })}>
        <div className="rp-page" style={{ maxWidth: 1440 }} onClick={(e) => e.stopPropagation()}>
          <div className="rp-row" style={{ marginBottom: 12, gap: 10 }}>
            <Tooltip title={t("editor.exit")}>
              <Button type="text" icon={<Icon name="back" size={16} />} onClick={leave} aria-label={t("editor.exit")} />
            </Tooltip>
            <Input
              variant="borderless"
              className="rp-title-input"
              value={draft.name}
              onChange={(e) => edit((d) => ({ ...d, name: e.target.value }))}
              maxLength={100}
            />
            {dirty && <span className="rp-pill">{t("editor.unsaved")}</span>}
            <span className="rp-grow" />
            <span className="rp-row rp-sm" style={{ gap: 6 }}>
              <Switch size="small" checked={draft.published} onChange={(v) => edit((d) => ({ ...d, published: v }))} />
              {t("common.publish")}
            </span>
            <Button type="primary" loading={saving} onClick={done}>
              {t("common.save")}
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
                    <Tooltip title={t("editor.afterSave")}>
                      <span className="rp-pill">{t("editor.unsaved")}</span>
                    </Tooltip>
                  )}
                  <Tooltip title={t("filter.properties")}>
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
                      { key: "time:month", label: t("filter.timeByMonth") },
                      { key: "time:day", label: t("filter.timeByDay") },
                      ...(hasLive ? [{ key: "time:minute", label: t("filter.timeByMinute") }] : []),
                      ...(allFields.length ? [{ type: "divider" as const }] : []),
                      ...allFields.map((f) => ({ key: `dimension:${f.code}`, label: t("text.labelCode", { label: f.label, code: f.code }) })),
                    ],
                    onClick: ({ key }) => {
                      const [kind, arg] = key.split(":") as ["time" | "dimension", string];
                      addFilter(kind, arg);
                    },
                  }}
                >
                  <Button type="text" icon={<Icon name="plus" size={14} />}>
                    {t("filter.add")}
                  </Button>
                </Dropdown>
              }
            />
          </div>
          <div>
            <div className="rp-grid" style={{ gap }} ref={gridRef}>
              {draft.charts.map((c) => (
                <ChartCard
                  key={c.chart_uuid}
                  dashboard={board.dashboard_uuid}
                  chart={c}
                  board={draft.style}
                  filters={defaults}
                  nonce={0}
                  live={isLive(board, c)}
                  style={{ gridColumn: `span ${c.width}`, cursor: "default" }}
                  data-editing="1"
                  data-sel={sel.kind === "card" && sel.id === c.chart_uuid ? "1" : undefined}
                  data-drag-over={overId === c.chart_uuid && dragId !== c.chart_uuid ? "1" : undefined}
                  head={
                    <span
                      className="rp-drag"
                      draggable
                      title={t("editor.dragMove")}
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
                      <Tooltip title={t("chart.edit")}>
                        <Button size="small" type="text" icon={<Icon name="pencil" size={13} />} onClick={() => void goEditor(c.chart_uuid)} />
                      </Tooltip>
                      <Tooltip title={t("common.remove")}>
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
                  <span className="rp-resize" title={t("editor.dragResize")} onPointerDown={(e) => startResize(e, c)} style={{ zIndex: 2 }} />
                </ChartCard>
              ))}
              <button
                type="button"
                className="rp-panel"
                style={{ gridColumn: "span 4", minHeight: 140, border: "1px dashed var(--line-2)", cursor: "pointer", color: "var(--fg-2)", font: "inherit" }}
                onClick={() => void goEditor("new")}
              >
                <Icon name="plus" size={18} />
                <div>{t("chart.add")}</div>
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

function useFieldsOf(board: Dashboard | undefined): { code: string; label: string }[] {
  return useMemo(() => {
    const m = new Map<string, string>();
    for (const ds of Object.values(board?.datasets ?? {})) {
      for (const f of ds.fields) if (f.kind === "dimension" && !m.has(f.code)) m.set(f.code, f.label);
    }
    return [...m.entries()].map(([code, label]) => ({ code, label }));
  }, [board?.datasets]);
}

function Props({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <>
      <div style={{ fontWeight: 650, fontSize: 15, marginBottom: 8 }}>{title}</div>
      {children}
    </>
  );
}

function BoardProps({ draft, edit }: { draft: Draft; edit: (fn: (d: Draft) => Draft) => void }) {
  const { data: summary } = useDashboardSummary();
  const s = draft.style;
  const set = (patch: Partial<BoardStyle>) => edit((d) => ({ ...d, style: { ...d.style, ...patch } }));
  return (
    <Props title={t("dashboard.settings")}>
      <div className="rp-props">
        <span className="k">{t("dashboard.group")}</span>
        <AutoComplete
          size="small"
          value={draft.group}
          options={summary?.groups.map((g) => ({ value: g.name, label: g.title }))}
          onChange={(v) => edit((d) => ({ ...d, group: v }))}
          placeholder={t("common.none")}
          maxLength={50}
        />
        <span className="k">{t("common.description")}</span>
        <Input.TextArea rows={2} value={draft.description} maxLength={500} onChange={(e) => edit((d) => ({ ...d, description: e.target.value }))} />
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>{t("style.canvas")}</Divider>
      <div className="rp-props">
        <span className="k">{t("style.background")}</span>
        <Swatches colors={CANVAS_SWATCHES} value={s.bg ?? "#f6f7f9"} onChange={(v) => set({ bg: v })} />
        <span className="k">{t("style.gap")}</span>
        <Seg value={s.gap ?? 14} options={[[8, t("style.compact")], [14, t("style.standard")], [20, t("style.loose")], [28, t("style.wide")]]} onChange={(v) => set({ gap: v })} />
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>{t("style.card")}</Divider>
      <div className="rp-props">
        <span className="k">{t("style.background")}</span>
        <Swatches colors={BG_SWATCHES} value={s.cardBg ?? "#ffffff"} onChange={(v) => set({ cardBg: v })} />
        <span className="k">{t("style.corner")}</span>
        <Seg value={s.radius ?? 12} options={[[0, t("style.square")], [6, t("style.small")], [12, t("style.medium")], [18, t("style.large")]]} onChange={(v) => set({ radius: v })} />
        <span className="k">{t("style.border")}</span>
        <Switch size="small" checked={s.border !== false} onChange={(v) => set({ border: v })} />
        <span className="k">{t("style.shadow")}</span>
        <Switch size="small" checked={!!s.shadow} onChange={(v) => set({ shadow: v })} />
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>{t("style.cardTitle")}</Divider>
      <div className="rp-props">
        <span className="k">{t("style.fontSize")}</span>
        <Select size="small" value={s.titleSize ?? 14} onChange={(v) => set({ titleSize: v })} options={[12, 13, 14, 15, 16, 18].map((v) => ({ value: v, label: `${v} px` }))} />
        <span className="k">{t("style.weight")}</span>
        <Seg value={s.titleWeight ?? 600} options={[[400, t("style.regular")], [600, t("style.semibold")], [700, t("style.bold")]]} onChange={(v) => set({ titleWeight: v })} />
        <span className="k">{t("style.color")}</span>
        <Swatches colors={TEXT_SWATCHES} value={s.titleColor ?? "#0f172a"} onChange={(v) => set({ titleColor: v })} />
        <span className="k">{t("style.align")}</span>
        <Seg value={s.titleAlign ?? "left"} options={[["left", t("style.left")], ["center", t("style.center")]]} onChange={(v) => set({ titleAlign: v })} />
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
    <Props title={t("style.cardSettings")}>
      <div className="rp-props">
        <span className="k">{t("common.title")}</span>
        <Input size="small" value={chart.title} onChange={(e) => onChange({ title: e.target.value })} />
        <span className="k">{t("style.showTitle")}</span>
        <Switch size="small" checked={cs.show !== false} onChange={(v) => setStyle({ show: v ? undefined : false })} />
        <span className="k">{t("style.fontSize")}</span>
        <Select
          size="small"
          allowClear
          placeholder={t("style.inherit")}
          value={cs.size}
          onChange={(v) => setStyle({ size: v })}
          options={[12, 13, 14, 15, 16, 18, 20].map((v) => ({ value: v, label: `${v} px` }))}
        />
        <span className="k">{t("style.color")}</span>
        <Swatches colors={TEXT_SWATCHES} value={cs.color} onChange={(v) => setStyle({ color: v })} allowInherit />
        <span className="k">{t("style.background")}</span>
        <Swatches colors={BG_SWATCHES} value={cs.bg} onChange={(v) => setStyle({ bg: v })} allowInherit />
        <span className="k">{t("style.width")}</span>
        <span className="rp-row">
          <InputNumber size="small" min={1} max={12} value={chart.width} onChange={(v) => v && onChange({ width: v })} />
          <span className="rp-xs rp-muted">{t("style.columns")}</span>
        </span>
        <span className="k">{t("style.height")}</span>
        <span className="rp-row">
          <InputNumber size="small" min={80} max={1200} step={10} value={chart.height} onChange={(v) => v && onChange({ height: v })} />
          <span className="rp-xs rp-muted">px</span>
        </span>
      </div>
      <Button block style={{ marginTop: 16 }} icon={<Icon name="pencil" size={14} />} onClick={onEdit}>
        {t("chart.edit")}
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
  const options = (vals?.ok ? vals.values : []).map(String);
  return (
    <Props title={t("filter.settings")}>
      <div className="rp-props">
        <span className="k">{t("common.title")}</span>
        <Input size="small" value={filter.title} onChange={(e) => onChange({ title: e.target.value })} />
        {filter.kind === "time" ? (
          <>
            <span className="k">{t("filter.grain")}</span>
            <Seg
              value={grain}
              options={[["month", t("filter.byMonth")], ["day", t("filter.byDay")], ["minute", t("filter.byMinute")]]}
              onChange={(v) => setProps({ grain: v, default: DEFAULT_RANGE[v], presets: undefined })}
            />
            <span className="k">{t("filter.commonRanges")}</span>
            <Checkbox.Group
              value={p.presets?.length ? p.presets : list.map((x) => x.id)}
              onChange={(v) => setProps({ presets: v as string[] })}
              options={list.map((x) => ({ value: x.id, label: x.label }))}
            />
            <span className="k">{t("common.defaultValue")}</span>
            <Select size="small" value={(p.default as string) ?? "all"} onChange={(v) => setProps({ default: v })} options={list.map((x) => ({ value: x.id, label: x.label }))} />
          </>
        ) : (
          <>
            <span className="k">{t("dataset.fields")}</span>
            <span className="rp-mono">{filter.field_code}</span>
            <span className="k">{t("filter.selection")}</span>
            <Seg value={p.mode ?? "multi"} options={[["multi", t("filter.multiple")], ["single", t("filter.single")]]} onChange={(v) => setProps({ mode: v })} />
            <span className="k">{t("filter.allowAll")}</span>
            <Switch size="small" checked={p.allow_all !== false} onChange={(v) => setProps({ allow_all: v })} />
            <span className="k">{t("filter.options")}</span>
            <Select
              size="small"
              mode="multiple"
              allowClear
              placeholder={t("common.all")}
              value={p.options ?? []}
              onChange={(v) => setProps({ options: v.length ? v : undefined })}
              options={options.map((v) => ({ value: v, label: v }))}
              maxTagCount="responsive"
            />
            <span className="k">{t("common.defaultValue")}</span>
            <Select
              size="small"
              mode={p.mode === "single" ? undefined : "multiple"}
              allowClear
              placeholder={t("common.all")}
              value={(p.default as string[] | undefined) ?? []}
              onChange={(v) => setProps({ default: Array.isArray(v) ? v : v ? [v] : [] })}
              options={(p.options?.length ? p.options : options).map((v) => ({ value: v, label: v }))}
              maxTagCount="responsive"
            />
          </>
        )}
      </div>
      <Divider plain orientation="left" style={{ fontSize: 12 }}>{t("filter.appliesTo")}</Divider>
      {charts.map((c) => {
        const ds = board.datasets[c.query.dataset];
        const linked = c.chart_uuid in filter.links;
        const target = filter.links[c.chart_uuid];
        const candidates = (ds?.fields ?? []).filter((f) => (filter.kind === "time" ? f.kind === "time" : f.kind === "dimension"));
        const auto =
          filter.kind === "time"
            ? ds?.time_field && (ds.time_grain ?? "month") === grain
              ? t("filter.autoField", { label: ds.fields.find((f) => f.code === ds.time_field)?.label })
              : t("filter.wrongGrain")
            : ds?.fields.some((f) => f.code === filter.field_code)
              ? t("filter.autoField", { label: ds.fields.find((f) => f.code === filter.field_code)?.label })
              : t("filter.noField");
        return (
          <div key={c.chart_uuid} className="rp-row" style={{ marginBottom: 6 }}>
            <span className="rp-sm rp-grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={c.title}>
              {c.title || t("text.untitled")}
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
                { value: "__none", label: t("filter.unlinked") },
              ]}
            />
          </div>
        );
      })}
      <Button danger block style={{ marginTop: 16 }} icon={<Icon name="trash" size={14} />} onClick={onRemove}>
        {t("filter.remove")}
      </Button>
    </Props>
  );
}
