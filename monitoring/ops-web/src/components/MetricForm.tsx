"use client";

import { Icon } from "@atlas/ui";
import { Button, Form, Input, Segmented, Select } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { useCan } from "@/lib/api";
import type { Preview, Problem } from "@/lib/monitoring";

import styles from "./edit.module.css";
import { type Draft, newDimension, newValue, problemAt, put } from "./form";

const EVERY = ([1, 5, 15, 60] as const).map((m) => ({ value: m, label: m === 60 ? t("query.hourly") : t("query.everyMinutes", { count: m }) }));

export function Wrong({ children }: { children: ReactNode }) {
  return children ? <div className={styles.wrong}>{children}</div> : null;
}

export function Remove({ label, onClick }: { label: string; onClick: () => void }) {
  return <Button type="text" aria-label={label} title={label} icon={<Icon name="x" size={14} />} onClick={onClick} />;
}

export function Add({ children, onClick }: { children: ReactNode; onClick: () => void }) {
  const { ownHint } = useCan();
  return (
    <Button size="small" title={ownHint} icon={<Icon name="plus" size={12} />} onClick={onClick}>
      {children}
    </Button>
  );
}

export function MetricForm({
  draft: d,
  change,
  sqlOpen,
  result,
  problems,
}: {
  draft: Draft;
  change: (part: Partial<Draft>) => void;
  sqlOpen: boolean;
  result: Preview | null;
  problems: Problem[];
}) {
  const sql = d.source === "sql";
  const used = new Set([...d.dimensions, ...d.values].map((x) => x.column));
  const loose = (result?.columns ?? []).filter((c) => !used.has(c.name));
  const queryProblem = problemAt(problems, "query");
  const switchTo = (source: Draft["source"]) =>
    change({ source, values: source === "promql" ? d.values.slice(0, 1).concat(d.values.length ? [] : [newValue("value")]) : d.values });
  return (
    <>
      <div className={styles.two}>
        <Form.Item label={t("query.source")}>
          <Segmented<Draft["source"]>
            value={d.source}
            onChange={switchTo}
            options={[
              { value: "sql", label: t("query.sql"), disabled: !sqlOpen, title: sqlOpen ? undefined : t("query.noSource") },
              { value: "promql", label: t("query.promql") },
            ]}
          />
        </Form.Item>
        {sql && (
          <Form.Item label={t("query.interval")}>
            <Select value={d.every_minutes} onChange={(every_minutes) => change({ every_minutes })} options={EVERY} aria-label={t("query.interval")} />
          </Form.Item>
        )}
      </div>
      <Form.Item label={t("query.statement")} required validateStatus={queryProblem ? "error" : undefined} help={queryProblem || undefined}>
        <Input.TextArea
          className={styles.code}
          aria-label={t("query.statement")}
          value={d.query}
          onChange={(e) => change({ query: e.target.value })}
          autoSize={{ minRows: sql ? 6 : 3, maxRows: 24 }}
          spellCheck={false}
          placeholder={sql ? "SELECT tenant_name, model, sum(cost) AS model_cost\nFROM dw.…\nGROUP BY tenant_name, model" : "sum by (service) (rate(http_requests_total[5m]))"}
        />
      </Form.Item>
      {loose.length > 0 && (
        <Form.Item label={t("query.unsetFields")} validateStatus="warning">
          {loose.map((c) => (
            <div key={c.name} className={styles.loose}>
              <span className="ops-mono">{c.name}</span>
              <Button size="small" onClick={() => change({ dimensions: [...d.dimensions, newDimension(c.name)] })}>
                {t("query.asGroup")}
              </Button>
              {sql && c.numeric && (
                <Button size="small" onClick={() => change({ values: [...d.values, newValue(c.name)] })}>
                  {t("query.asValue")}
                </Button>
              )}
            </div>
          ))}
        </Form.Item>
      )}
      <Form.Item label={t("query.groupFields")} tooltip={t("query.groupNote")}>
        {d.dimensions.map((x, i) => {
          const wrong = problemAt(problems, `dimensions.${i}`);
          const set = (part?: Partial<typeof x>) => change({ dimensions: put(d.dimensions, i, part) });
          return (
            <div key={i} className={styles.row}>
              <Input className={styles.code} aria-label={t("query.groupFields")} value={x.column} status={wrong ? "error" : undefined} placeholder={sql ? t("query.fieldExample") : t("query.labelExample")} onChange={(e) => set({ column: e.target.value })} />
              <Input aria-label={t("query.groupLabel")} value={x.name} placeholder={t("query.groupLabelExample")} maxLength={60} onChange={(e) => set({ name: e.target.value })} />
              <Remove label={t("query.removeGroup")} onClick={() => set()} />
              <Wrong>{wrong}</Wrong>
            </div>
          );
        })}
        <Add onClick={() => change({ dimensions: [...d.dimensions, newDimension()] })}>{t("query.addGroup")}</Add>
      </Form.Item>
      <Form.Item label={t("query.valueFields")} required tooltip={t("query.valueNote")} className={styles.last}>
        {d.values.map((x, i) => {
          const wrong = problemAt(problems, `values.${i}`);
          const set = (part?: Partial<typeof x>) => change({ values: put(d.values, i, part) });
          return (
            <div key={i} className={styles.row}>
              <Input className={styles.code} aria-label={t("query.valueFields")} value={x.column} status={wrong ? "error" : undefined} placeholder={sql ? t("query.valueExample") : t("query.valueNameExample")} onChange={(e) => set({ column: e.target.value })} />
              <Input aria-label={t("query.valueLabel")} value={x.name} placeholder={t("query.valueLabelExample")} maxLength={60} onChange={(e) => set({ name: e.target.value })} />
              <Input aria-label={t("query.unit")} value={x.unit} placeholder={t("query.unit")} maxLength={12} style={{ maxWidth: 100 }} onChange={(e) => set({ unit: e.target.value })} />
              <Remove label={t("query.removeValue")} onClick={() => set()} />
              <Wrong>{wrong}</Wrong>
            </div>
          );
        })}
        {(sql || !d.values.length) && <Add onClick={() => change({ values: [...d.values, newValue()] })}>{t("query.addValue")}</Add>}
        <Wrong>{problemAt(problems, "values")}</Wrong>
      </Form.Item>
    </>
  );
}
