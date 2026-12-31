"use client";

import { DataTable, dateTime, errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Segmented, Spin, Tag } from "antd";
import { type ReactNode, useState } from "react";

import type { Cell } from "./api";
import { cellText } from "./cell";
import { t } from "./i18n";
import styles from "./query.module.css";
import { QueryText } from "./QueryText";
import type { QueryLanguage } from "./tokens";

export interface ResultColumn {
  name: string;
  number: boolean;
  title: string;
  unit: string;
}

export interface QueryResult {
  columns: ResultColumn[];
  rows: Record<string, Cell>[];
  more: boolean;
  ms: number;
  until: string | null;
  askedAt: string;
  executed: string | null;
}

export interface ResultPaneProps {
  language: QueryLanguage;
  result: QueryResult | null;
  error: unknown;
  running: boolean;
  stale: boolean;
  tags?: ReactNode;
  notice?: ReactNode;
  mark?: { title: string; of: (row: number) => ReactNode };
  order?: number[];
}

type Tab = "rows" | "executed";

const PAGE = 8;

export function wrongLine(error: unknown): number | undefined {
  const line = error instanceof ApiError ? error.details.line : 0;
  return typeof line === "number" && line > 0 ? line : undefined;
}

function summary({ rows, more, ms, until, askedAt }: QueryResult): string {
  const count = rows.length;
  const seconds = (ms / 1000).toFixed(2);
  const at = dateTime(until ?? askedAt);
  if (until) return more ? t("result.firstUntil", { count, seconds, at }) : t("result.allUntil", { count, seconds, at });
  return more ? t("result.firstAsked", { count, seconds, at }) : t("result.allAsked", { count, seconds, at });
}

export function ResultPane({ language, result, error, running, stale, tags, notice, mark, order }: ResultPaneProps) {
  const [tab, setTab] = useState<Tab>("rows");
  if (error) {
    const line = wrongLine(error);
    return <Alert className={styles.refused} type="error" showIcon message={errorText(error as Error, line ? t("result.atLine", { line }) : "")} />;
  }
  if (!result) return <div className={styles.idle}>{running ? <Spin size="small" /> : t("result.runFirst")}</div>;
  const shown = result.executed === null ? "rows" : tab;
  return (
    <>
      <div className={styles.resultHead}>
        {result.executed === null ? (
          <b>{t("result.title")}</b>
        ) : (
          <Segmented<Tab>
            size="small"
            value={shown}
            onChange={setTab}
            options={[
              { value: "rows", label: t("common.result") },
              { value: "executed", label: t("result.executed") },
            ]}
          />
        )}
        {stale ? <Tag color="warning">{t("result.stale")}</Tag> : tags}
        <span className={styles.summary}>{summary(result)}</span>
      </div>
      {notice && <div className={styles.resultNotice}>{notice}</div>}
      {shown === "executed" ? <QueryText bare language={language} text={result.executed ?? ""} /> : <Rows result={result} running={running} mark={mark} order={order} />}
    </>
  );
}

interface Line {
  at: number;
  row: Record<string, Cell>;
}

function Rows({ result, running, mark, order }: { result: QueryResult; running: boolean } & Pick<ResultPaneProps, "mark" | "order">) {
  const lines: Line[] = (order ?? result.rows.map((_, i) => i)).flatMap((at) => {
    const row = result.rows[at];
    return row ? [{ at, row }] : [];
  });
  return (
    <DataTable<Line>
      inset
      rowKey="at"
      className={styles.raw}
      dataSource={lines}
      loading={running}
      empty={t("result.empty")}
      scroll={{ x: "max-content" }}
      pagination={{ pageSize: PAGE, simple: true, showSizeChanger: false, hideOnSinglePage: true }}
      columns={[
        ...result.columns.map((c) => ({
          title: <ColumnTitle column={c} />,
          key: `c.${c.name}`,
          align: c.number ? ("right" as const) : undefined,
          render: (_: unknown, { row }: Line) => cellText(c.name, row[c.name] ?? null),
        })),
        ...(mark ? [{ title: mark.title, key: "mark", width: 90, render: (_: unknown, { at }: Line) => mark.of(at) }] : []),
      ]}
    />
  );
}

export function ColumnTitle({ column }: { column: Omit<ResultColumn, "number"> }) {
  const { name, title, unit } = column;
  if (!title || title === name) return <span className={styles.code}>{name}</span>;
  return (
    <>
      {unit ? t("field.withUnit", { title, unit }) : title}
      <div className={styles.columnName}>{name}</div>
    </>
  );
}
