"use client";

/**
 * 看板最上面一排筛选器（概要设计 §7.2）：对下面所有图同时生效。时间给几个常用范围，也能自己选起止
 * （按月、按日，指标库的到分钟）；
 * 维度可以多选或单选，可选项是字段的全部取值（或筛选器属性里限定的几个）。
 *
 * ★ 看的人改了只在这次浏览里生效；编辑看板时设的是默认值。
 */
import { Icon } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Checkbox, DatePicker, Input, Popover, Radio, Spin } from "antd";
import dayjs from "dayjs";
import { useMemo, useState, type ReactNode } from "react";

import { api } from "@/lib/api";
import { useTimePresets } from "@/lib/hooks";
import type { BoardFilter, Dashboard, TimeGrain } from "@/lib/types";

export type FilterValues = Record<string, unknown>;

export function defaultValues(filters: BoardFilter[]): FilterValues {
  return Object.fromEntries(
    filters.map((f) => [f.filter_uuid, f.props.default ?? (f.kind === "time" ? "all" : [])]),
  );
}

/** 维度筛选的可选项从哪个数据集取：第一张有这个字段的图的数据集 */
export function valueSource(board: Pick<Dashboard, "charts" | "datasets">, field: string | null): string | null {
  if (!field) return null;
  for (const c of board.charts) {
    const ds = board.datasets[c.query.dataset];
    if (ds?.readable && ds.fields.some((f) => f.code === field && !ds.missing.includes(field))) return ds.dataset_uuid;
  }
  return null;
}

export function useFieldValues(dataset: string | null, field: string | null) {
  return useQuery({
    queryKey: ["values", dataset, field],
    queryFn: () =>
      api.post("/query/values", {
        dataset: dataset!,
        field: field!,
      }),
    enabled: !!dataset && !!field,
    staleTime: 300_000,
  });
}

export function timeText(value: unknown, presets: { id: string; label: string }[]): string {
  if (value && typeof value === "object") {
    const v = value as { from?: string; to?: string };
    // 到分钟的存成 2026-12-25T10:30
    return `${v.from ?? "…"} ~ ${v.to ?? "…"}`.replaceAll("T", " ");
  }
  return presets.find((p) => p.id === value)?.label ?? "全部";
}

export function FilterBar({
  board,
  values,
  onChange,
  extra,
  right,
  chipProps,
  after,
}: {
  board: Pick<Dashboard, "filters" | "charts" | "datasets">;
  values: FilterValues;
  onChange: (v: FilterValues) => void;
  extra?: ReactNode;
  right?: ReactNode;
  chipProps?: (f: BoardFilter) => Record<string, unknown>;
  /** 看板编辑：每个筛选器后面的属性按钮 */
  after?: (f: BoardFilter) => ReactNode;
}) {
  if (!board.filters.length && !extra) return null;
  return (
    <div className="rp-filterbar">
      {board.filters.map((f) => (
        <span key={f.filter_uuid} className="rp-row" style={{ gap: 2 }}>
          <FilterChip
            filter={f}
            board={board}
            value={values[f.filter_uuid]}
            onChange={(v) => onChange({ ...values, [f.filter_uuid]: v })}
            extraProps={chipProps?.(f)}
          />
          {after?.(f)}
        </span>
      ))}
      {extra}
      <span className="rp-grow" />
      {right}
    </div>
  );
}

function FilterChip({
  filter,
  board,
  value,
  onChange,
  extraProps,
}: {
  filter: BoardFilter;
  board: Pick<Dashboard, "charts" | "datasets">;
  value: unknown;
  onChange: (v: unknown) => void;
  extraProps?: Record<string, unknown>;
}) {
  const { data: presets } = useTimePresets();
  const [open, setOpen] = useState(false);
  const grain = filter.props.grain ?? "month";
  const list = presets ? presets[grain] : [];
  const allowed = filter.props.presets?.length ? list.filter((p) => filter.props.presets!.includes(p.id)) : list;
  let text: string;
  if (filter.kind === "time") text = timeText(value, list);
  else {
    const arr = Array.isArray(value) ? (value as string[]) : value ? [String(value)] : [];
    text = arr.length === 0 ? "全部" : arr.length <= 2 ? arr.join("、") : `${arr[0]} 等 ${arr.length} 个`;
  }
  const content =
    filter.kind === "time" ? (
      <TimePanel
        grain={grain}
        presets={allowed}
        value={value}
        onPick={(v) => {
          onChange(v);
          setOpen(false);
        }}
      />
    ) : (
      <DimPanel filter={filter} board={board} value={value} onChange={onChange} />
    );
  return (
    <Popover open={open} onOpenChange={setOpen} trigger="click" placement="bottomLeft" content={content}>
      <button type="button" className="rp-chip" {...extraProps}>
        <Icon name={filter.kind === "time" ? "calendar" : "filter"} size={14} />
        <span className="k">{filter.title}</span>
        <span className="v">{text}</span>
        <Icon name="down" size={13} />
      </button>
    </Popover>
  );
}

function TimePanel({
  grain,
  presets,
  value,
  onPick,
}: {
  grain: TimeGrain;
  presets: { id: string; label: string }[];
  value: unknown;
  onPick: (v: unknown) => void;
}) {
  const [range, setRange] = useState<[dayjs.Dayjs | null, dayjs.Dayjs | null] | null>(null);
  const minute = grain === "minute";
  const fmt = minute ? "YYYY-MM-DDTHH:mm" : grain === "month" ? "YYYY-MM" : "YYYY-MM-DD";
  return (
    <div style={{ width: minute ? 330 : 280 }}>
      <div className="rp-row rp-wrap" style={{ gap: 6 }}>
        {presets.map((p) => (
          <Button key={p.id} size="small" type={value === p.id ? "primary" : "default"} onClick={() => onPick(p.id)}>
            {p.label}
          </Button>
        ))}
      </div>
      <div className="rp-xs rp-muted" style={{ margin: "12px 0 6px" }}>
        自己选起止（含两端）
      </div>
      <DatePicker.RangePicker
        picker={grain === "month" ? "month" : "date"}
        showTime={minute ? { format: "HH:mm" } : false}
        format={minute ? "YYYY-MM-DD HH:mm" : undefined}
        disabledDate={minute ? (d) => d.isAfter(dayjs(), "day") : undefined}
        size="small"
        value={range ?? undefined}
        onChange={(v) => setRange(v as [dayjs.Dayjs | null, dayjs.Dayjs | null] | null)}
        style={{ width: "100%" }}
      />
      <div className="rp-row" style={{ justifyContent: "flex-end", marginTop: 8 }}>
        <Button
          size="small"
          type="primary"
          disabled={!range?.[0] || !range?.[1]}
          onClick={() => onPick({ from: range![0]!.format(fmt), to: range![1]!.format(fmt) })}
        >
          确定
        </Button>
      </div>
    </div>
  );
}

function DimPanel({
  filter,
  board,
  value,
  onChange,
}: {
  filter: BoardFilter;
  board: Pick<Dashboard, "charts" | "datasets">;
  value: unknown;
  onChange: (v: unknown) => void;
}) {
  const source = valueSource(board, filter.field_code);
  const { data, isLoading } = useFieldValues(source, filter.field_code);
  const [q, setQ] = useState("");
  const all = useMemo(() => {
    const vals = (data?.ok ? data.values : []).map(String);
    return filter.props.options?.length ? vals.filter((v) => filter.props.options!.includes(v)) : vals;
  }, [data, filter.props.options]);
  const shown = all.filter((v) => !q || v.toLowerCase().includes(q.toLowerCase()));
  const picked = Array.isArray(value) ? (value as string[]) : [];
  const single = filter.props.mode === "single";
  const allowAll = filter.props.allow_all !== false;
  if (!source) return <div className="rp-sm rp-muted" style={{ width: 220 }}>无可选值</div>;
  return (
    <div style={{ width: 240 }}>
      <Input size="small" placeholder="搜取值" allowClear value={q} onChange={(e) => setQ(e.target.value)} />
      <div style={{ maxHeight: 260, overflow: "auto", margin: "8px 0" }}>
        {isLoading && <Spin size="small" />}
        {data && !data.ok && <div className="rp-sm rp-warn-text">{data.failure.message}</div>}
        {single ? (
          <Radio.Group
            value={picked[0] ?? "__all"}
            onChange={(e) => onChange(e.target.value === "__all" ? [] : [e.target.value])}
            style={{ display: "flex", flexDirection: "column", gap: 4 }}
          >
            {allowAll && <Radio value="__all">全部</Radio>}
            {shown.map((v) => (
              <Radio key={v} value={v}>
                {v}
              </Radio>
            ))}
          </Radio.Group>
        ) : (
          <Checkbox.Group
            value={picked}
            onChange={(v) => onChange(v)}
            style={{ display: "flex", flexDirection: "column", gap: 4 }}
            options={shown.map((v) => ({ label: v, value: v }))}
          />
        )}
      </div>
      {!single && allowAll && (
        <Button size="small" type="link" style={{ padding: 0 }} onClick={() => onChange([])}>
          清空（全部）
        </Button>
      )}
    </div>
  );
}
