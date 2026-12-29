"use client";

import { errorText, Icon, Rich } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Button, Input, Modal, Select, Tooltip } from "antd";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { AGG_FNS, check, insideAgg, segments, suggest, type ExprField } from "@/lib/expr";
import { TYPE_TEXT, formatValue, typeFormat } from "@/lib/format";
import type { DataType, Dataset, DatasetMetric } from "@/lib/types";

import { FieldType } from "./common";
import { Seg } from "./StyleControls";
import { TrialGroups } from "./TrialGroups";

const FN_HELP: { fn: string; text?: string; sample: (n: string, d: string) => string }[] = [
  { fn: "SUM", sample: (n) => `SUM([${n}])` },
  { fn: "AVG", sample: (n) => `AVG([${n}])` },
  { fn: "COUNT", text: t("metric.countHint"), sample: () => "COUNT(*)" },
  { fn: "COUNT DISTINCT", sample: (_, d) => `COUNT(DISTINCT [${d}])` },
  { fn: "MAX", sample: (n) => `MAX([${n}])` },
  { fn: "MIN", sample: (n) => `MIN([${n}])` },
];

function wordBefore(src: string, cursor: number): string {
  const m = /\[?[^\s[\]()（）+\-*/×÷−,，]+$/.exec(src.slice(0, cursor));
  return m ? m[0] : "";
}

function useDebounced<T>(v: T, ms: number): T {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}

export function MetricEditor({
  open,
  ds,
  metric,
  onClose,
  onSaved,
}: {
  open: boolean;
  ds: Dataset;
  metric: DatasetMetric | null;
  onClose: () => void;
  onSaved: (d: Dataset) => void;
}) {
  const { message } = App.useApp();
  const [name, setName] = useState("");
  const [dataType, setDataType] = useState<DataType>("decimal");
  const [typeTouched, setTypeTouched] = useState(false);
  const [expr, setExpr] = useState("");
  const [desc, setDesc] = useState("");
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState(0);
  const [pick, setPick] = useState(0);
  const [closedAt, setClosedAt] = useState<number | null>(null);
  const [saving, setSaving] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);

  const fields: ExprField[] = useMemo(
    () => ds.fields.filter((f) => !f.missing).map((f) => ({ code: f.code, label: f.label, kind: f.kind, hidden: f.hidden })),
    [ds.fields],
  );
  const groupable = ds.fields.filter((f) => !f.missing && f.kind !== "number");
  const [by, setBy] = useState<string>("");

  useEffect(() => {
    if (!open) return;
    setName(metric?.name ?? "");
    setDataType(metric?.data_type ?? "decimal");
    setTypeTouched(!!metric);
    setExpr(metric?.display ?? "");
    setDesc(metric?.description ?? "");
    setQ("");
    setBy(groupable.find((f) => f.kind === "dimension")?.code ?? "");
    setTimeout(() => box.current?.focus(), 50);
  }, [open, metric]); // eslint-disable-line react-hooks/exhaustive-deps

  const parsed = useMemo(() => check(expr, fields), [expr, fields]);
  const settled = useDebounced(expr, 500);
  const trialOn = open && ds.readable && parsed.ok && settled === expr;
  const { data: trial, isFetching: trying } = useQuery({
    queryKey: ["trial", ds.dataset_uuid, settled, by],
    queryFn: () => api.post("/query/trial", { dataset: ds.dataset_uuid, expr: settled, by: by || undefined }),
    enabled: trialOn,
    staleTime: 60_000,
    retry: false,
  });
  const live = trialOn ? trial : undefined;

  useEffect(() => {
    if (!typeTouched && live?.ok) setDataType(live.suggested_type);
  }, [live, typeTouched]);

  const word = wordBefore(expr, cursor);
  const tips = closedAt === cursor ? [] : suggest(word.replace(/^\[/, ""), fields.filter((f) => !f.hidden || f.kind === "number"));
  useEffect(() => setPick(0), [word]);

  const insertAt = (text: string, replace = 0) => {
    const el = box.current;
    const at = el ? el.selectionStart : expr.length;
    const end = el ? el.selectionEnd : expr.length;
    const next = expr.slice(0, at - replace) + text + expr.slice(end);
    const caret = at - replace + text.length;
    setExpr(next);
    setCursor(caret);
    requestAnimationFrame(() => {
      el?.focus();
      el?.setSelectionRange(caret, caret);
    });
  };

  const insertField = (f: ExprField) => {
    const at = box.current?.selectionStart ?? expr.length;
    if (insideAgg(expr, at)) insertAt(`[${f.label}]`);
    else insertAt(f.kind === "number" ? `SUM([${f.label}])` : `COUNT(DISTINCT [${f.label}])`);
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!tips.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setPick((p) => (p + (e.key === "ArrowDown" ? 1 : tips.length - 1)) % tips.length);
    } else if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      insertAt(tips[pick]!.insert, word.length);
    } else if (e.key === "Escape") {
      e.stopPropagation();
      setClosedAt(cursor);
    }
  };

  const segs = useMemo(() => {
    let at = 0;
    return segments(expr).map((s) => {
      const start = at;
      at += s.text.length;
      const err = !parsed.ok && parsed.pos != null && parsed.pos >= start && parsed.pos < at && expr.trim() !== "";
      return { ...s, cls: err ? `${s.cls} err` : s.cls };
    });
  }, [expr, parsed]);

  const save = async () => {
    if (!name.trim()) {
      message.warning(t("metric.enterName"));
      return;
    }
    setSaving(true);
    try {
      const body = { name: name.trim(), data_type: dataType, expr, description: desc.trim() || null, version: ds.version };
      const out = metric
        ? await api.put(`/datasets/${ds.dataset_uuid}/metrics/${metric.metric_uuid}`, body)
        : await api.post(`/datasets/${ds.dataset_uuid}/metrics`, body);
      message.success(t("common.saved"));
      onSaved(out);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const fmt = typeFormat(dataType);
  const sampleNum = fields.find((f) => f.kind === "number")?.label ?? t("metric.sampleSales");
  const sampleDim = fields.find((f) => f.kind === "dimension")?.label ?? t("metric.sampleProvince");
  const shown = fields.filter((f) => !q || f.label.includes(q) || f.code.toLowerCase().includes(q.toLowerCase()));
  const groups = live?.ok ? live.groups : [];
  const warnings = live?.ok ? live.warnings : parsed.warnings;

  return (
    <Modal
      title={metric ? t("metric.edit") : t("metric.new")}
      open={open}
      onCancel={onClose}
      width={1120}
      keyboard={false}
      maskClosable={false}
      destroyOnHidden
      footer={
        <div className="rp-row" style={{ justifyContent: "flex-end" }}>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="primary" loading={saving} disabled={!parsed.ok} onClick={save}>
            {t("common.save")}
          </Button>
        </div>
      }
    >
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1.2fr 1.4fr", gap: 16, marginBottom: 14 }}>
        <label>
          <div className="rp-sm" style={{ marginBottom: 4 }}>{t("common.name")}</div>
          <Input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} placeholder={t("metric.nameExample")} />
        </label>
        <div>
          <div className="rp-sm" style={{ marginBottom: 4 }}>{t("metric.dataType")}</div>
          <span className="rp-row">
            <Seg
              value={dataType}
              options={(["integer", "decimal", "percent"] as DataType[]).map((t) => [t, TYPE_TEXT[t]] as [DataType, string])}
              onChange={(v) => {
                setDataType(v);
                setTypeTouched(true);
              }}
            />
          </span>
        </div>
        <label>
          <div className="rp-sm" style={{ marginBottom: 4 }}>{t("common.description")}</div>
          <Input value={desc} maxLength={500} onChange={(e) => setDesc(e.target.value)} placeholder={t("text.optional")} />
        </label>
      </div>
      <div className="rp-expr">
        <div className="rp-expr-col">
          <div className="rp-sm" style={{ fontWeight: 600, marginBottom: 6 }}>{t("dataset.fields")}</div>
          <Input size="small" allowClear placeholder={t("metric.searchFields")} value={q} onChange={(e) => setQ(e.target.value)} style={{ marginBottom: 6 }} />
          {(["number", "other"] as const).map((g) => {
            const list = shown.filter((f) => (g === "number" ? f.kind === "number" : f.kind !== "number"));
            if (!list.length) return null;
            return (
              <div key={g}>
                <div className="rp-xs rp-muted" style={{ margin: "8px 0 4px" }}>{g === "number" ? t("field.number") : t("metric.dimensionsTime")}</div>
                {list.map((f) => (
                  <div key={f.code} className="rp-field-item" onClick={() => insertField(f)} title={t("metric.insert", { label: f.label })}>
                    <FieldType kind={f.kind} />
                    <span className="rp-grow">{f.label}</span>
                    {f.hidden && <span className="rp-pill" style={{ fontSize: 11 }}>{t("chart.hidden")}</span>}
                    <span className="t rp-mono">{f.code}</span>
                  </div>
                ))}
              </div>
            );
          })}
        </div>
        <div style={{ minWidth: 0 }}>
          <div className="rp-sm rp-row" style={{ marginBottom: 6, gap: 6 }}>
            <b>{t("metric.expression")}</b>
            <Tooltip title={t("metric.expressionHint")}>
              <span className="rp-muted" style={{ display: "inline-flex", cursor: "help" }}>
                <Icon name="info" size={14} />
              </span>
            </Tooltip>
          </div>
          <div className="rp-expr-box">
            <pre aria-hidden>
              {segs.map((s, i) => (
                <span key={i} className={s.cls || undefined}>
                  {s.text}
                </span>
              ))}
              {"\n"}
            </pre>
            <textarea
              ref={box}
              spellCheck={false}
              value={expr}
              aria-label={t("metric.expression")}
              onChange={(e) => {
                setExpr(e.target.value);
                setCursor(e.target.selectionStart);
                setClosedAt(null);
              }}
              onSelect={(e) => setCursor(e.currentTarget.selectionStart)}
              onKeyDown={onKey}
              onBlur={() => setTimeout(() => setClosedAt(cursor), 150)}
            />
            {tips.length > 0 && (
              <div className="rp-suggest" style={{ top: "100%", left: 8, marginTop: 4 }} role="listbox">
                {tips.map((t, i) => (
                  <div
                    key={t.text + t.note}
                    role="option"
                    aria-selected={i === pick}
                    onMouseDown={(e) => {
                      e.preventDefault();
                      insertAt(t.insert, word.length);
                    }}
                  >
                    <span>{t.text}</span>
                    <span className="rp-xs rp-muted">{t.note}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="rp-row" style={{ margin: "8px 0 10px" }}>
            {[
              ["+", " + "],
              ["−", " - "],
              ["×", " * "],
              ["÷", " / "],
              ["(", "("],
              [")", ")"],
            ].map(([t, ins]) => (
              <Button key={t} size="small" type="text" className="rp-mono" onClick={() => insertAt(ins!)}>
                {t}
              </Button>
            ))}
            <span className="rp-grow" />
            <Button size="small" type="link" onClick={() => setExpr("")}>
              {t("filter.clear")}
            </Button>
          </div>
          {!parsed.ok ? (
            <div className="rp-sm rp-warn-text">
              <Icon name="warn" size={13} /> {parsed.error}
            </div>
          ) : !ds.readable ? (
            <div className="rp-sm rp-ok">
              <Icon name="check" size={13} /> <Rich>{t.rich("metric.validNoAccess", { span: (said) => <span className="rp-muted">{said}</span> })}</Rich>
            </div>
          ) : live && !live.ok ? (
            <div className="rp-sm rp-warn-text">
              <Icon name="warn" size={13} /> {"error" in live ? live.error : live.failure.message}
            </div>
          ) : (
            <div className="rp-sm rp-ok">
              <Icon name="check" size={13} /> {t("metric.valid")}
              {live?.ok && (
                <>
                  <Rich>{t.rich("metric.overall", { value: <b>{formatValue(live.value, fmt)}</b> })}</Rich>
                </>
              )}
              {(trying || settled !== expr) && <span className="rp-spin" style={{ marginLeft: 8, verticalAlign: -2 }} />}
            </div>
          )}
          {warnings.map((w) => (
            <div key={w} className="rp-xs rp-warn-text" style={{ marginTop: 4 }}>
              <span className="rp-pill" data-tone="warn" style={{ fontSize: 11 }}>
                {t("metric.warning")}
              </span>{" "}
              {w}
            </div>
          ))}
          {parsed.ok && ds.readable && groupable.length > 0 && (
            <>
              <div className="rp-row rp-sm" style={{ margin: "12px 0 6px" }}>
                <Rich>{t.rich("metric.tryBy", { select: <Select
                  size="small"
                  style={{ width: 140 }}
                  value={by}
                  onChange={setBy}
                  options={[{ value: "", label: t("promql.noGroup") }, ...groupable.map((f) => ({ value: f.code, label: f.label }))]}
                /> })}</Rich>
              </div>
              <TrialGroups groups={groups} fmt={fmt} />
            </>
          )}
        </div>
        <div className="rp-expr-col">
          <div className="rp-sm" style={{ fontWeight: 600, marginBottom: 6 }}>{t("metric.functions")}</div>
          {FN_HELP.map((h) => (
            <Tooltip key={h.fn} placement="left" title={<span className="rp-mono">{h.sample(sampleNum, sampleDim)}</span>}>
              <button
                type="button"
                className="rp-fn"
                onClick={() => insertAt(h.fn === "COUNT DISTINCT" ? "COUNT(DISTINCT " : `${h.fn}(`)}
              >
                <span className="rp-sm">
                  <b className="rp-mono" style={{ color: "#7c3aed" }}>{h.fn}</b> {AGG_FNS[h.fn] ?? t("metric.countDistinct")}
                </span>
                {h.text && <span className="rp-xs rp-muted">{h.text}</span>}
              </button>
            </Tooltip>
          ))}
        </div>
      </div>
    </Modal>
  );
}
