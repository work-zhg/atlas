"use client";

import type { CatalogOut, GapOut, MetricOut, RuleDef, RuleProblemOut } from "@atlas/api-types/monitoring";
import { Icon } from "@atlas/ui";
import { Alert, Button, Card, Checkbox, Collapse, Form, Input, InputNumber, Select } from "antd";
import { Fragment, type ReactNode } from "react";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";
import { LEVELS, problemAt, withAnother, withLevel, withMetric, without } from "@/lib/rule";

import styles from "./biz.module.css";
import { ChannelPick, ObjectPick } from "./picks";
import { LEVEL, SPAN } from "./tags";

const NO_DIMENSION = "";

export function RuleForm({
  value,
  onChange,
  catalog,
  metrics,
  problems,
  gap,
  readOnly,
}: {
  value: RuleDef;
  onChange: (next: RuleDef) => void;
  catalog: CatalogOut;
  metrics: MetricOut[];
  problems: RuleProblemOut[];
  gap: GapOut | null;
  readOnly: boolean;
}) {
  const { data: me } = useMe();
  const metric = catalog.metrics.find((m) => m.key === value.metric);
  const dimensions = metric?.dimensions ?? [];
  const within = dimensions.find((d) => d.key === value.within);
  const set = (change: Partial<RuleDef>) => onChange({ ...value, ...change });
  const wrong = (field: string) => {
    const said = problemAt(problems, field);
    return said ? { validateStatus: "error" as const, help: said } : {};
  };
  const byDimension = dimensions.map((d) => ({ value: d.key, label: d.title }));

  return (
    <Form layout="vertical" component={false} disabled={readOnly}>
      <Card title={t("rule.subject")}>
        <Form.Item label={t("rule.name")} required {...wrong("name")}>
          <Input value={value.name} maxLength={60} placeholder={t("rule.nameExample")} onChange={(e) => set({ name: e.target.value })} />
        </Form.Item>
        <div className={styles.two}>
          <Form.Item label={t("rule.metric")} {...wrong("metric")}>
            <Select
              value={metric ? value.metric : undefined}
              onChange={(key: string) => {
                const next = catalog.metrics.find((m) => m.key === key);
                if (next) onChange(withMetric(value, next));
              }}
              options={me?.categories
                .map((c) => ({ label: c.title, options: metrics.filter((m) => m.category === c.key).map((m) => ({ value: m.key, label: titled(m) })) }))
                .filter((group) => group.options.length > 0)}
            />
          </Form.Item>
          <Form.Item label={t("rule.span")}>
            <Select
              value={value.span}
              onChange={(span) => set({ span })}
              options={(["month", "day"] as const).map((span) => ({ value: span, label: SPAN[span] }))}
            />
          </Form.Item>
        </div>
        {gap && <Gap gap={gap} />}
        <div className={styles.two}>
          <Form.Item label={t("rule.group")} {...wrong("group")}>
            <Select value={value.group} onChange={(group) => set({ group })} options={[{ value: NO_DIMENSION, label: t("rule.noGroup") }, ...byDimension]} />
          </Form.Item>
          <Form.Item label={t("rule.filter")} {...wrong("within")}>
            <Select value={value.within} onChange={(key) => set({ within: key, only: [] })} options={[{ value: NO_DIMENSION, label: t("rule.noFilter") }, ...byDimension]} />
          </Form.Item>
        </div>
        {metric && within && (
          <Form.Item label={within.title} required {...wrong("only")}>
            <ObjectPick key={`${metric.key}:${within.key}`} metric={metric.key} dimension={within.key} value={value.only} onChange={(only) => set({ only })} />
          </Form.Item>
        )}
      </Card>
      <Card
        title={t("rule.conditions")}
        extra={
          !readOnly &&
          value.levels.length < LEVELS.length && (
            <Button size="small" icon={<Icon name="plus" size={13} />} onClick={() => onChange(withAnother(value))}>
              {t("condition.add")}
            </Button>
          )
        }
      >
        <div className={styles.levels}>
          <Head>{t("condition.title")}</Head>
          <Head>{metric?.unit ? t("condition.valueIn", { unit: metric.unit }) : t("condition.value")}</Head>
          <Head>{t("level.title")}</Head>
          <Head>{t("rule.channels")}</Head>
          <span className={styles.levelHead} />
          {value.levels.map((level, i) => {
            const number = problemAt(problems, `levels.${i}.value`);
            const channels = problemAt(problems, `levels.${i}.channels`);
            return (
              <Fragment key={i}>
                <Select
                  aria-label={t("condition.title")}
                  value={level.op}
                  onChange={(op) => onChange(withLevel(value, i, { op }))}
                  options={[
                    { value: "above", label: t("condition.isAbove") },
                    { value: "below", label: t("condition.isBelow") },
                  ]}
                />
                <InputNumber
                  aria-label={t("condition.value")}
                  value={level.value}
                  controls={false}
                  status={number ? "error" : undefined}
                  style={{ width: "100%" }}
                  onChange={(typed) => onChange(withLevel(value, i, { value: typed }))}
                />
                <Select
                  aria-label={t("level.title")}
                  value={level.level}
                  status={problemAt(problems, "levels") ? "error" : undefined}
                  onChange={(one) => onChange(withLevel(value, i, { level: one }))}
                  options={LEVELS.map((one) => ({ value: one, label: LEVEL[one] }))}
                />
                <div className={styles.who}>
                  <ChannelPick value={level.channels} wrong={!!channels} onChange={(held) => onChange(withLevel(value, i, { channels: held }))} />
                </div>
                {!readOnly && value.levels.length > 1 ? (
                  <Button type="text" aria-label={t("condition.remove")} title={t("condition.remove")} icon={<Icon name="x" size={14} />} onClick={() => onChange(without(value, i))} />
                ) : (
                  <span />
                )}
                {[number, channels].map(
                  (said) =>
                    said && (
                      <div key={said} className={styles.wrong}>
                        {said}
                      </div>
                    ),
                )}
              </Fragment>
            );
          })}
          {problemAt(problems, "levels") && <div className={styles.wrong}>{problemAt(problems, "levels")}</div>}
        </div>
      </Card>
      <Collapse
        style={{ background: "var(--bg-1)" }}
        items={[
          {
            key: "more",
            label: t("common.advancedSettings"),
            children: (
              <>
                <div className={styles.two}>
                  <Form.Item label={t("rule.remind")} extra={t("rule.remindNote")}>
                    <Select
                      value={value.remind}
                      onChange={(remind) => set({ remind })}
                      options={[
                        { value: "daily", label: t("remind.daily") },
                        { value: "never", label: t("remind.never") },
                      ]}
                    />
                  </Form.Item>
                  <Form.Item label={t("rule.window")}>
                    <Select
                      value={value.window}
                      onChange={(window) => set({ window })}
                      options={[
                        { value: "daytime", label: catalog.notify_hours.replace("-", "–") },
                        { value: "anytime", label: t("window.anytime") },
                      ]}
                    />
                  </Form.Item>
                </div>
                <Checkbox checked={value.tell_recovery} onChange={(e) => set({ tell_recovery: e.target.checked })}>
                  {t("rule.tellRecovery")}
                </Checkbox>
              </>
            ),
          },
        ]}
      />
    </Form>
  );
}

const titled = (metric: MetricOut) => (metric.unit ? t("rule.metricIn", { metric: metric.title, unit: metric.unit }) : metric.title);

function Head({ children }: { children: ReactNode }) {
  return <span className={styles.levelHead}>{children}</span>;
}

function Gap({ gap }: { gap: GapOut }) {
  const names = gap.names.join(t("common.listSeparator"));
  return (
    <Alert
      className={styles.notice}
      type="warning"
      showIcon
      message={gap.count > gap.names.length ? t("gap.more", { names, count: gap.count, note: gap.note }) : t("gap.these", { names, note: gap.note })}
      action={
        <a href={gap.link} target="_blank" rel="noopener">
          {gap.link_text}
        </a>
      }
    />
  );
}
