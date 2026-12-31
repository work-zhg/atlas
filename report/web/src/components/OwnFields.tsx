"use client";

import { Caption, FieldList, MetricFields } from "@atlas/views-ui";
import { errorText } from "@atlas/ui";
import { Select, Spin } from "antd";

import { t } from "@/i18n";
import { ENDPOINT } from "@/lib/api";
import { quoted } from "@/lib/dataset";
import { useColumns, useTables } from "@/lib/hooks";
import type { Connection } from "@/lib/types";

import styles from "./data.module.css";

export interface OwnFieldsProps {
  conns: Connection[];
  conn: Connection | undefined;
  table: string | undefined;
  fixed: boolean;
  onConn: (id: string) => void;
  onTable: (name: string) => void;
  onPick: (name: string) => void;
}

export function OwnFields({ conns, conn, table, fixed, onConn, onTable, onPick }: OwnFieldsProps) {
  return (
    <>
      <Select<string>
        value={conn?.conn_uuid}
        onChange={onConn}
        disabled={fixed}
        title={fixed ? t("dataset.sourceFixed") : undefined}
        aria-label={t("source.one")}
        placeholder={t("problem.sourceDeleted")}
        options={conns.map((c) => ({ value: c.conn_uuid, label: c.name }))}
      />
      {conn?.kind === "prometheus" ? (
        <MetricFields endpoint={`${ENDPOINT}/connections/${conn.conn_uuid}`} onPick={onPick} />
      ) : (
        conn && <Tables conn={conn} table={table} onTable={onTable} onPick={onPick} />
      )}
    </>
  );
}

function Tables({ conn, table, onTable, onPick }: Pick<OwnFieldsProps, "table" | "onTable" | "onPick"> & { conn: Connection }) {
  const tables = useTables(conn.conn_uuid);
  const columns = useColumns(conn.conn_uuid, table);
  const error = tables.error ?? columns.error;
  const about = tables.data?.find((one) => one.name === table)?.comment;
  return (
    <>
      <Select<string>
        showSearch
        optionFilterProp="label"
        value={table}
        onChange={onTable}
        loading={tables.isLoading}
        aria-label={t("source.table")}
        placeholder={t("source.chooseTable")}
        notFoundContent={t("source.noTables")}
        options={tables.data?.map(({ name, comment }) => ({ value: name, label: comment ? t("text.labelCode", { label: comment, code: name }) : name }))}
      />
      {error && <span className={styles.bad}>{errorText(error)}</span>}
      {table && columns.isLoading && <Spin size="small" />}
      {table && columns.data && (
        <>
          <Caption name={table}>
            <span>{about}</span>
          </Caption>
          <FieldList
            fields={columns.data.columns.map((c) => ({ name: c.name, title: c.label === c.name ? "" : c.label, hint: c.db_type }))}
            onPick={(name) => onPick(quoted(conn.kind, name))}
          />
        </>
      )}
    </>
  );
}
