"use client";

import { Icon } from "@atlas/ui";
import { Button, Form, Input, Segmented, Select } from "antd";
import type { ReactNode } from "react";

import { useCan } from "@/lib/api";
import type { Preview, Problem } from "@/lib/monitoring";

import styles from "./edit.module.css";
import { type Draft, newDimension, newValue, problemAt, put } from "./form";

const EVERY = ([1, 5, 15, 60] as const).map((m) => ({ value: m, label: m === 60 ? "每小时" : `每 ${m} 分钟` }));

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
        <Form.Item label="数据来源">
          <Segmented<Draft["source"]>
            value={d.source}
            onChange={switchTo}
            options={[
              { value: "sql", label: "业务数据（SQL）", disabled: !sqlOpen, title: sqlOpen ? undefined : "未配置数据源" },
              { value: "promql", label: "系统指标（PromQL）" },
            ]}
          />
        </Form.Item>
        {sql && (
          <Form.Item label="执行周期">
            <Select value={d.every_minutes} onChange={(every_minutes) => change({ every_minutes })} options={EVERY} aria-label="执行周期" />
          </Form.Item>
        )}
      </div>
      <Form.Item label="查询语句" required validateStatus={queryProblem ? "error" : undefined} help={queryProblem || undefined}>
        <Input.TextArea
          className={styles.code}
          aria-label="查询语句"
          value={d.query}
          onChange={(e) => change({ query: e.target.value })}
          autoSize={{ minRows: sql ? 6 : 3, maxRows: 24 }}
          spellCheck={false}
          placeholder={sql ? "SELECT tenant_name, model, sum(cost) AS model_cost\nFROM dw.…\nGROUP BY tenant_name, model" : "sum by (service) (rate(http_requests_total[5m]))"}
        />
      </Form.Item>
      {loose.length > 0 && (
        <Form.Item label="未设置的字段" validateStatus="warning">
          {loose.map((c) => (
            <div key={c.name} className={styles.loose}>
              <span className="ops-mono">{c.name}</span>
              <Button size="small" onClick={() => change({ dimensions: [...d.dimensions, newDimension(c.name)] })}>
                设为分组字段
              </Button>
              {sql && c.numeric && (
                <Button size="small" onClick={() => change({ values: [...d.values, newValue(c.name)] })}>
                  设为数值字段
                </Button>
              )}
            </div>
          ))}
        </Form.Item>
      )}
      <Form.Item label="分组字段" tooltip="每组取值单独判断、单独告警">
        {d.dimensions.map((x, i) => {
          const wrong = problemAt(problems, `dimensions.${i}`);
          const set = (part?: Partial<typeof x>) => change({ dimensions: put(d.dimensions, i, part) });
          return (
            <div key={i} className={styles.row}>
              <Input className={styles.code} aria-label="分组字段" value={x.column} status={wrong ? "error" : undefined} placeholder={sql ? "字段，例如 tenant_name" : "标签，例如 service"} onChange={(e) => set({ column: e.target.value })} />
              <Input aria-label="分组字段的显示名称" value={x.name} placeholder="显示名称，例如 企业" maxLength={60} onChange={(e) => set({ name: e.target.value })} />
              <Remove label="删除分组字段" onClick={() => set()} />
              <Wrong>{wrong}</Wrong>
            </div>
          );
        })}
        <Add onClick={() => change({ dimensions: [...d.dimensions, newDimension()] })}>添加分组字段</Add>
      </Form.Item>
      <Form.Item label="数值字段" required tooltip="用于触发条件的计算和比较" className={styles.last}>
        {d.values.map((x, i) => {
          const wrong = problemAt(problems, `values.${i}`);
          const set = (part?: Partial<typeof x>) => change({ values: put(d.values, i, part) });
          return (
            <div key={i} className={styles.row}>
              <Input className={styles.code} aria-label="数值字段" value={x.column} status={wrong ? "error" : undefined} placeholder={sql ? "字段，例如 model_cost" : "名称，例如 memory_gb"} onChange={(e) => set({ column: e.target.value })} />
              <Input aria-label="数值字段的显示名称" value={x.name} placeholder="显示名称，例如 模型费用" maxLength={60} onChange={(e) => set({ name: e.target.value })} />
              <Input aria-label="单位" value={x.unit} placeholder="单位" maxLength={12} style={{ maxWidth: 100 }} onChange={(e) => set({ unit: e.target.value })} />
              <Remove label="删除数值字段" onClick={() => set()} />
              <Wrong>{wrong}</Wrong>
            </div>
          );
        })}
        {(sql || !d.values.length) && <Add onClick={() => change({ values: [...d.values, newValue()] })}>添加数值字段</Add>}
        <Wrong>{problemAt(problems, "values")}</Wrong>
      </Form.Item>
    </>
  );
}
