"use client";

import { Icon, SearchInput, useDebounced } from "@atlas/ui";
import { Select, type SelectProps, Spin } from "antd";
import Link from "next/link";
import { type ReactNode, useState } from "react";

import { type DataView, useMetrics } from "./api";
import { t } from "./i18n";
import { KIND, TYPE } from "./labels";
import styles from "./query.module.css";
import { isLocked } from "./views";

export interface Field {
  name: string;
  title: string;
  hint?: string;
  locked?: boolean;
}

export function FieldList({ fields, tall, onPick }: { fields: Field[]; tall?: boolean; onPick?: (name: string) => void }) {
  return (
    <div className={tall ? `${styles.fields} ${styles.tall}` : styles.fields}>
      {fields.map((f) => (
        <button key={f.name} type="button" disabled={f.locked || !onPick} title={f.locked ? t("view.filteredBySystem") : f.hint} onClick={() => onPick?.(f.name)}>
          <span className={styles.code}>{f.name}</span>
          {f.locked ? <Icon name="lock" size={13} /> : <span>{f.title}</span>}
        </button>
      ))}
    </div>
  );
}

const hintOf = ({ title, unit, type }: DataView["columns"][number]) =>
  unit ? t("field.hintWithUnit", { title, unit, type: TYPE[type] }) : t("field.hint", { title, type: TYPE[type] });

export function ViewFields({
  views,
  value,
  onChange,
  onPick,
}: {
  views: DataView[];
  value: string | undefined;
  onChange: (name: string) => void;
  onPick?: (name: string) => void;
}) {
  const view = views.find((v) => v.name === value) ?? views[0];
  const option = (v: DataView) => ({ value: v.name, label: v.title });
  const kinds = (["platform", "tenant"] as const).filter((kind) => views.some((v) => v.kind === kind));
  const options: SelectProps<string>["options"] =
    kinds.length > 1 ? kinds.map((kind) => ({ label: KIND[kind], options: views.filter((v) => v.kind === kind).map(option) })) : views.map(option);
  return (
    <>
      <Select<string>
        value={view?.name}
        onChange={onChange}
        aria-label={t("view.one")}
        placeholder={t("view.noneReadable")}
        options={options}
      />
      {view && (
        <>
          <Caption name={view.name}>
            <Link href={`/views/${view.name}`} target="_blank" rel="noopener">
              {t("view.previewData")}
            </Link>
          </Caption>
          <FieldList fields={view.columns.map((c) => ({ name: c.name, title: c.title, hint: hintOf(c), locked: isLocked(view, c.name) }))} onPick={onPick} />
        </>
      )}
    </>
  );
}

export function Caption({ name, children }: { name: string; children?: ReactNode }) {
  return (
    <div className={styles.caption}>
      <span className={styles.code}>{name}</span>
      {children}
    </div>
  );
}

export function MetricFields({ endpoint, onPick }: { endpoint: string; onPick?: (name: string) => void }) {
  const [typed, setTyped] = useState("");
  const { data, isError } = useMetrics(endpoint, useDebounced(typed.trim(), 300));
  return (
    <>
      <SearchInput value={typed} onChange={setTyped} width="100%" placeholder={t("metric.search")} aria-label={t("metric.search")} />
      {data?.data.length ? (
        <FieldList tall fields={data.data.map((m) => ({ name: m.name, title: m.help, hint: m.help }))} onPick={onPick} />
      ) : (
        <div className={styles.none}>{data ? t("metric.noMatch") : isError ? t("common.loadFailed") : <Spin size="small" />}</div>
      )}
    </>
  );
}
