"use client";

import { Button, Dropdown, Empty, Table, type TableProps } from "antd";
import type { AnyObject } from "antd/es/_util/type";
import type { MouseEvent, ReactNode } from "react";

import { t } from "./i18n";
import { Rich } from "./localized";
import { errorText } from "./error";
import { MoreGlyph } from "./glyphs";
import styles from "./ui.module.css";

function onControl(e: MouseEvent<HTMLElement>): boolean {
  const target = e.target as HTMLElement;
  return (
    !e.currentTarget.contains(target) ||
    target.closest("a, button, input, textarea, label, [role='switch'], [role='combobox'], .ant-select") !== null
  );
}

export interface DataTableProps<T extends AnyObject> extends Omit<TableProps<T>, "size" | "bordered" | "locale" | "loading"> {
  empty?: ReactNode;
  error?: unknown;
  onRetry?: () => void;
  loading?: boolean;
  onOpen?: (row: T) => void;
  inset?: boolean;
}

const MIN_WIDTH = 88;

function withMinWidth<T extends AnyObject>(columns: TableProps<T>["columns"]): TableProps<T>["columns"] {
  return columns?.map((c) =>
    "children" in c || c.minWidth || !c.title ? c : { ...c, minWidth: typeof c.width === "number" ? c.width : MIN_WIDTH },
  );
}

export function DataTable<T extends AnyObject>({
  empty = t("list.empty"),
  error,
  onRetry,
  loading,
  onOpen,
  onRow,
  inset,
  columns,
  pagination = false,
  ...rest
}: DataTableProps<T>) {
  const hasRows = !!rest.dataSource?.length;
  const failed = error != null && !loading && !hasRows;
  const table = (
    <Table<T>
      {...rest}
      columns={withMinWidth(columns)}
      size={inset ? "small" : "middle"}
      loading={loading}
      pagination={pagination}
      locale={{ emptyText: loading ? " " : failed ? <Failed error={error} onRetry={onRetry} /> : <Blank>{empty}</Blank> }}
      onRow={
        onOpen
          ? (row, index) => {
              const own = onRow?.(row, index);
              return {
                ...own,
                className: `${styles.open} ${own?.className ?? ""}`,
                onClick: (e) => {
                  own?.onClick?.(e);
                  if (!onControl(e)) onOpen(row);
                },
              };
            }
          : onRow
      }
    />
  );
  const body = <div className={inset ? styles.table : `${styles.table} ${styles.frame}`}>{table}</div>;
  if (error == null || !hasRows) return body;
  return (
    <>
      <div className={styles.stale} role="alert">
        <Rich>{t.rich("list.stale", { error: errorText(error) })}</Rich>
        {onRetry && <a onClick={onRetry}>{t("common.retry")}</a>}
      </div>
      {body}
    </>
  );
}

function Blank({ children }: { children: ReactNode }) {
  return (
    <div className={styles.empty}>
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={children} />
    </div>
  );
}

function Failed({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className={styles.empty} role="alert">
      <div><Rich>{t.rich("common.loadFailedBecause", { error: errorText(error) })}</Rich></div>
      {onRetry && (
        <Button size="small" style={{ marginTop: 10 }} onClick={onRetry}>
          {t("common.retry")}
        </Button>
      )}
    </div>
  );
}

export function NameCell({ name, sub, mono, tags }: { name: ReactNode; sub?: ReactNode; mono?: boolean; tags?: ReactNode }) {
  return (
    <div>
      <div className={styles.name}>
        <b>{name}</b>
        {tags}
      </div>
      {sub && <div className={mono ? `${styles.nameSub} ${styles.mono}` : styles.nameSub}>{sub}</div>}
    </div>
  );
}

export interface RowAction {
  key: string;
  label: ReactNode;
  onClick: () => void;
  primary?: boolean;
  danger?: boolean;
  disabled?: boolean;
  loading?: boolean;
  hint?: string;
  icon?: ReactNode;
}

const MAX_PRIMARY = 2;

export function RowActions({ items }: { items: (RowAction | false | null | undefined)[] }) {
  const all = items.filter((i): i is RowAction => Boolean(i));
  const shown = all.filter((i) => i.primary && !i.danger).slice(0, MAX_PRIMARY);
  const safe = all.filter((i) => !shown.includes(i) && !i.danger);
  const danger = all.filter((i) => i.danger);
  const entry = (i: RowAction) => ({
    key: i.key,
    label: i.label,
    icon: i.icon,
    danger: i.danger,
    disabled: i.disabled || i.loading,
    title: i.hint,
    onClick: i.onClick,
  });
  return (
    <span className={styles.actions}>
      {shown.map((i) => (
        <Button key={i.key} type="text" size="small" disabled={i.disabled} loading={i.loading} title={i.hint} onClick={i.onClick}>
          {i.label}
        </Button>
      ))}
      {safe.length + danger.length > 0 && (
        <Dropdown
          trigger={["click"]}
          placement="bottomRight"
          menu={{
            items: [...safe.map(entry), ...(safe.length && danger.length ? [{ type: "divider" as const }] : []), ...danger.map(entry)],
            onClick: (e) => e.domEvent.stopPropagation(),
          }}
        >
          <Button type="text" size="small" aria-label={t("list.moreActions")} icon={<MoreGlyph />} />
        </Dropdown>
      )}
    </span>
  );
}
