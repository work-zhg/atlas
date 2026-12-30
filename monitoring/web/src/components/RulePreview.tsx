"use client";

import type { MetricOut, ObjectOut, ReachOut, RuleDef, RulePreviewOut, Threshold } from "@atlas/api-types/monitoring";
import { DataTable, EmptyState, ErrorBox } from "@atlas/ui";
import type { UseQueryResult } from "@tanstack/react-query";
import { Card, Spin, Tag } from "antd";

import { t } from "@/i18n";
import { useChannelNames } from "@/lib/channels";
import { amount, monthDay } from "@/lib/format";

import styles from "./biz.module.css";
import { DataUntil } from "./data";
import { LevelTag } from "./tags";
import { TrendChart } from "./TrendChart";

export const OBJECTS_SHOWN = 6;

interface Limit {
  level: Threshold["level"];
  op: Threshold["op"];
  value: number;
  reach: ReachOut | null;
}

export function RulePreview({
  definition,
  metric,
  result,
  page,
  onPage,
  onChoose,
}: {
  definition: RuleDef;
  metric: MetricOut | undefined;
  result: UseQueryResult<RulePreviewOut>;
  page: number;
  onPage: (page: number) => void;
  onChoose: (key: string) => void;
}) {
  const { data, error, refetch, isPlaceholderData } = result;
  if (error) {
    return (
      <Card title={t("common.preview")}>
        <ErrorBox error={error} onRetry={() => void refetch()} />
      </Card>
    );
  }
  if (!data) {
    return (
      <Card title={t("common.preview")}>
        <Spin style={{ display: "block", margin: "80px 0" }} />
      </Card>
    );
  }
  if (!data.until || !metric) {
    return (
      <Card title={t("common.preview")}>
        <EmptyState>{data.until ? t("preview.pickMetric") : t("preview.noData")}</EmptyState>
      </Card>
    );
  }
  const limits = definition.levels.flatMap(({ level, op, value }, i): Limit[] => (value === null ? [] : [{ level, op, value, reach: data.reach[i] ?? null }]));
  return (
    <>
      <Card
        className={isPlaceholderData ? styles.stale : undefined}
        title={
          <span className={styles.title}>
            {t("common.preview")}
            {limits.length > 0 && <Now firing={data.firing} grouped={!!definition.group} />}
          </span>
        }
        extra={<DataUntil until={data.until} />}
      >
        {data.chosen ? (
          <div className={styles.stack}>
            <div>
              {definition.group && <b>{data.chosen.name}</b>}
              <TrendChart trend={{ unit: metric.unit, digits: metric.digits, span: definition.span, current: data.current, previous: data.previous, thresholds: limits }} name={metric.title} />
            </div>
            {limits.length > 0 && <Reached limits={limits} monthly={definition.span === "month"} unit={metric.unit} />}
            {definition.group && (
              <Objects
                data={data}
                title={metric.dimensions.find((d) => d.key === definition.group)?.title ?? t("alert.object")}
                page={page}
                onPage={onPage}
                onChoose={onChoose}
              />
            )}
          </div>
        ) : (
          <EmptyState>{definition.within && !definition.only.length ? t("preview.pickObjects") : t("preview.noObjects")}</EmptyState>
        )}
      </Card>
      <Card title={t("preview.message")} className={isPlaceholderData ? styles.stale : undefined}>
        <Note note={data.note} />
      </Card>
    </>
  );
}

function Now({ firing, grouped }: { firing: number; grouped: boolean }) {
  if (!firing) return <Tag>{t("preview.notReached")}</Tag>;
  return <Tag color="error">{grouped ? t("preview.manyReached", { count: firing }) : t("preview.reached")}</Tag>;
}

function Reached({ limits, monthly, unit }: { limits: Limit[]; monthly: boolean; unit: string }) {
  const on = (day: string | null | undefined) => (day ? <b>{monthDay(day)}</b> : <span className={styles.sub}>{t("preview.never")}</span>);
  return (
    <DataTable<Limit>
      inset
      rowKey="level"
      dataSource={limits}
      columns={[
        {
          title: t("condition.title"),
          minWidth: 160,
          render: (_, l) => (
            <span className={styles.condition}>
              <LevelTag level={l.level} />
              {l.op === "above" ? t("condition.above", { number: amount(l.value, unit) }) : t("condition.below", { number: amount(l.value, unit) })}
            </span>
          ),
        },
        ...(monthly
          ? [
              { title: t("preview.thisMonthOn"), render: (_: unknown, l: Limit) => on(l.reach?.this_on) },
              { title: t("preview.lastMonthOn"), render: (_: unknown, l: Limit) => on(l.reach?.last_on) },
            ]
          : [
              {
                title: t("preview.recentDays"),
                render: (_: unknown, l: Limit) => (l.reach?.days ? <b>{t("preview.days", { count: l.reach.days })}</b> : on(null)),
              },
            ]),
      ]}
    />
  );
}

function Objects({ data, title, page, onPage, onChoose }: { data: RulePreviewOut; title: string; page: number; onPage: (page: number) => void; onChoose: (key: string) => void }) {
  return (
    <div className={styles.objects}>
      <DataTable<ObjectOut>
        inset
        rowKey="key"
        dataSource={data.objects}
        empty={t("preview.noObjects")}
        pagination={{
          current: page,
          pageSize: OBJECTS_SHOWN,
          total: data.count,
          onChange: onPage,
          showSizeChanger: false,
          hideOnSinglePage: true,
          simple: true,
          showTotal: (count) => t("preview.objects", { count }),
        }}
        columns={[
          {
            title,
            render: (_, o) => (
              <a role="button" tabIndex={0} aria-current={o.key === data.chosen?.key ? "true" : undefined} onClick={() => onChoose(o.key)}>
                {o.name}
              </a>
            ),
          },
          { title: t("alert.value"), align: "right", render: (_, o) => o.value ?? "—" },
          { title: t("level.title"), width: 100, render: (_, o) => (o.level ? <LevelTag level={o.level} /> : "—") },
        ]}
      />
    </div>
  );
}

function Note({ note }: { note: RulePreviewOut["note"] }) {
  const names = useChannelNames();
  if (!note) return <span className={styles.sub}>{t("preview.fillFirst")}</span>;
  return (
    <>
      <div className={styles.message}>
        <b>{note.title}</b>
        {note.body}
      </div>
      <div className={styles.sub} style={{ marginTop: 8 }}>
        {note.channels.length ? t("preview.sendTo", { who: names(note.channels) }) : t("preview.sendToNone")}
      </div>
    </>
  );
}
