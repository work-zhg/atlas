"use client";

import { Button, Dropdown, Empty, Table, type TableProps } from "antd";
import type { AnyObject } from "antd/es/_util/type";
import type { MouseEvent, ReactNode } from "react";

import { errorText } from "./error";
import { MoreGlyph } from "./glyphs";
import styles from "./ui.module.css";

/** 点在行里的按钮、链接、勾选框上，或弹出的菜单里，不算点这一行。 */
function onControl(e: MouseEvent<HTMLElement>): boolean {
  const target = e.target as HTMLElement;
  return (
    !e.currentTarget.contains(target) ||
    target.closest("a, button, input, textarea, label, [role='switch'], [role='combobox'], .ant-select") !== null
  );
}

export interface DataTableProps<T extends AnyObject> extends Omit<TableProps<T>, "size" | "bordered" | "locale" | "loading"> {
  /** 没有数据时说什么：为什么是空的、下一步做什么 */
  empty?: ReactNode;
  /** 取数失败：显示原因和重试，不显示成「没有数据」 */
  error?: unknown;
  onRetry?: () => void;
  loading?: boolean;
  /** 点这一行（进详情）。行里的按钮、链接照常 */
  onOpen?: (row: T) => void;
  /** 放在卡片、抽屉、弹窗里：没有外框、行更紧 */
  inset?: boolean;
}

/** 没写宽度的列最窄到这里（含左右留白，约四个字）。不设的话，旁边的列内容一长，这一列会被挤成一字一行 */
const MIN_WIDTH = 88;

/** 浏览器只把 width 当成「最好这么宽」，放不下时照样往下压；同时写成最小宽度才算数 */
function withMinWidth<T extends AnyObject>(columns: TableProps<T>["columns"]): TableProps<T>["columns"] {
  return columns?.map((c) =>
    "children" in c || c.minWidth || !c.title ? c : { ...c, minWidth: typeof c.width === "number" ? c.width : MIN_WIDTH },
  );
}

/**
 * 表格：全平台只用这一个，不直接用 antd 的 Table（尺寸、外框、空状态、分页条在这里统一）。
 *
 * ★ 数据会越来越多的列表必须服务端分页：配 usePaging，把 pagination(total) 传进来。
 *   不传就是不分页，只给数量有上限的（几条配置、一条记录的几个版本）。
 * ★ 内容放不下时在表格里左右滚动，不会把后面的列撑到框外。
 */
export function DataTable<T extends AnyObject>({
  empty = "暂无数据",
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
        刷新失败，下面是之前取到的：{errorText(error)}
        {onRetry && <a onClick={onRetry}>重试</a>}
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
      <div>没有取到数据：{errorText(error)}</div>
      {onRetry && (
        <Button size="small" style={{ marginTop: 10 }} onClick={onRetry}>
          重试
        </Button>
      )}
    </div>
  );
}

export interface RowAction {
  key: string;
  label: ReactNode;
  onClick: () => void;
  /** 直接露在外面的，最多两个；其余进「…」 */
  primary?: boolean;
  /** 删除、停用这类：只会出现在「…」里，和别的隔开 */
  danger?: boolean;
  disabled?: boolean;
  loading?: boolean;
  /** 不能点的原因，或补充说明 */
  hint?: string;
  icon?: ReactNode;
}

const MAX_PRIMARY = 2;

/**
 * 一行、一张卡片的操作。条件不成立的直接传 false，会跳过。
 *
 *     <RowActions items={[can && { key: "edit", label: "编辑", primary: true, onClick }, …]} />
 */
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
          <Button type="text" size="small" aria-label="更多操作" icon={<MoreGlyph />} />
        </Dropdown>
      )}
    </span>
  );
}
