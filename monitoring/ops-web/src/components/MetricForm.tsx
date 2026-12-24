"use client";

import { Icon } from "@atlas/ui";
import { Button, Input, Segmented, Select, Tag } from "antd";
import type { ReactNode } from "react";

import type { Preview, Problem } from "@/lib/monitoring";

import { newDimension, newValue, problemAt, put, type Draft } from "./form";
import styles from "./edit.module.css";

const EVERY = ([1, 5, 15, 60] as const).map((m) => ({ value: m, label: m === 60 ? "每小时" : `每 ${m} 分钟` }));

export function Wrong({ children }: { children: ReactNode }) {
  return children ? <div className={styles.wrong}>{children}</div> : null;
}

export function Remove({ label, onClick }: { label: string; onClick: () => void }) {
  return <Button type="text" size="small" aria-label={label} title={label} icon={<Icon name="x" size={14} />} onClick={onClick} />;
}

export function Add({ children, onClick }: { children: ReactNode; onClick: () => void }) {
  return (
    <Button size="small" icon={<Icon name="plus" size={12} />} onClick={onClick}>
      {children}
    </Button>
  );
}

/** 第一块：查什么数。result：最近一次试运行，用它提示还有哪几列没说明 */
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
  return (
    <div className={styles.form}>
      <div className={styles.line}>
        <Segmented<Draft["source"]>
          value={d.source}
          onChange={(source) => change({ source, values: source === "promql" ? d.values.slice(0, 1).concat(d.values.length ? [] : [newValue("value")]) : d.values })}
          options={[
            { value: "sql", label: "SQL", disabled: !sqlOpen, title: sqlOpen ? undefined : "还没有分析库" },
            { value: "promql", label: "PromQL" },
          ]}
        />
        {sql && <Select value={d.every_minutes} onChange={(every_minutes) => change({ every_minutes })} options={EVERY} style={{ width: 130 }} aria-label="多久查一次" />}
        <span className="ops-sub">{sql ? "分析库里的业务数据：费用、数量" : "Prometheus 里的监控指标：内存、请求量"}</span>
      </div>
      <div>
        <Input.TextArea
          className={styles.code}
          aria-label={sql ? "SQL" : "PromQL"}
          value={d.query}
          onChange={(e) => change({ query: e.target.value })}
          autoSize={{ minRows: sql ? 6 : 3, maxRows: 24 }}
          spellCheck={false}
          status={problemAt(problems, "query") ? "error" : undefined}
          placeholder={sql ? "SELECT tenant_name, model, sum(cost) AS model_cost\nFROM dw.…\nGROUP BY tenant_name, model" : "sum by (service) (rate(http_requests_total[5m]))"}
        />
        <Wrong>{problemAt(problems, "query")}</Wrong>
      </div>
      {loose.length > 0 && (
        <div className={styles.loose}>
          这些列还没说明是什么：
          {loose.map((c) => (
            <Tag key={c.name}>
              <b className="ops-mono">{c.name}</b> <a onClick={() => change({ dimensions: [...d.dimensions, newDimension(c.name)] })}>当维度</a>
              {sql && c.numeric && (
                <>
                  {" "}
                  <a onClick={() => change({ values: [...d.values, newValue(c.name)] })}>当值</a>
                </>
              )}
            </Tag>
          ))}
        </div>
      )}
      <div>
        <div className={styles.label}>
          维度 <span className="ops-sub">按什么分开算，每种组合单独告警；不分就空着</span>
        </div>
        {d.dimensions.map((x, i) => {
          const wrong = problemAt(problems, `dimensions.${i}`);
          const set = (part?: Partial<typeof x>) => change({ dimensions: put(d.dimensions, i, part) });
          return (
            <div key={i} className={styles.row}>
              <Input className={styles.code} aria-label="维度的列" value={x.column} status={wrong ? "error" : undefined} placeholder={sql ? "列，如 tenant_name" : "标签，如 service"} onChange={(e) => set({ column: e.target.value })} />
              <Input aria-label="维度的名称" value={x.name} placeholder="名称，如 企业" maxLength={60} onChange={(e) => set({ name: e.target.value })} />
              <Remove label="删除这个维度" onClick={() => set()} />
              <Wrong>{wrong}</Wrong>
            </div>
          );
        })}
        <Add onClick={() => change({ dimensions: [...d.dimensions, newDimension()] })}>加维度</Add>
      </div>
      <div>
        <div className={styles.label}>
          值 <span className="ops-sub">拿来判断的数，触发条件里写它的列名</span>
        </div>
        {d.values.map((x, i) => {
          const wrong = problemAt(problems, `values.${i}`);
          const set = (part?: Partial<typeof x>) => change({ values: put(d.values, i, part) });
          return (
            <div key={i} className={styles.row}>
              <Input className={styles.code} aria-label="值的列" value={x.column} status={wrong ? "error" : undefined} placeholder={sql ? "列，如 model_cost" : "起个英文名，如 memory_gb"} onChange={(e) => set({ column: e.target.value })} />
              <Input aria-label="值的名称" value={x.name} placeholder="名称，如 模型费用" maxLength={60} onChange={(e) => set({ name: e.target.value })} />
              <Input aria-label="值的单位" value={x.unit} placeholder="单位，如 元" maxLength={12} style={{ maxWidth: 110 }} onChange={(e) => set({ unit: e.target.value })} />
              <Remove label="删除这个值" onClick={() => set()} />
              <Wrong>{wrong}</Wrong>
            </div>
          );
        })}
        {(sql || !d.values.length) && <Add onClick={() => change({ values: [...d.values, newValue()] })}>加值</Add>}
        <Wrong>{problemAt(problems, "values")}</Wrong>
      </div>
    </div>
  );
}
