"use client";

import { Input, type InputProps, Segmented } from "antd";
import Link from "next/link";
import type { ReactNode } from "react";

import { BackGlyph, SearchGlyph } from "./glyphs";
import styles from "./ui.module.css";

export interface PageHeadProps {
  title: ReactNode;
  /** 标题后面的标签（状态、类型） */
  tags?: ReactNode;
  /** 一句说明。页面是干什么的写在这里，不要用蓝色提示条 */
  sub?: ReactNode;
  /** 右侧按钮，主按钮放最后 */
  extra?: ReactNode;
  /** 详情页：返回到哪 */
  back?: string;
  icon?: ReactNode;
}

/** 页头：列表页和详情页同一个。 */
export function PageHead({ title, tags, sub, extra, back, icon }: PageHeadProps) {
  return (
    <div className={styles.head}>
      {back && (
        <Link href={back} aria-label="返回" className={styles.back}>
          <BackGlyph />
        </Link>
      )}
      {icon}
      <div className={styles.headMain}>
        <h1 className={styles.headTitle}>
          {title}
          {tags}
        </h1>
        {sub && <div className={styles.headSub}>{sub}</div>}
      </div>
      {extra && <div className={styles.headExtra}>{extra}</div>}
    </div>
  );
}

/** 列表上方一行：左边先搜索、再筛选；右边（extra）放按钮。 */
export function ListToolbar({ children, extra }: { children?: ReactNode; extra?: ReactNode }) {
  return (
    <div className={styles.toolbar}>
      {children}
      {extra && <div className={styles.toolbarExtra}>{extra}</div>}
    </div>
  );
}

/** 搜索框：边打边搜（配 useDebounced），没有搜索按钮。 */
export function SearchInput({
  value,
  onChange,
  width = 260,
  ...rest
}: { value: string; onChange: (value: string) => void; width?: number } & Omit<InputProps, "value" | "onChange" | "width">) {
  return (
    <Input
      allowClear
      prefix={<SearchGlyph />}
      style={{ width }}
      {...rest}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

/** 状态筛选：带数量的分段按钮。 */
export function CountFilter<K extends string>({
  value,
  onChange,
  options,
}: {
  value: K;
  onChange: (value: K) => void;
  options: { value: K; label: ReactNode; count?: number }[];
}) {
  return (
    <Segmented<K>
      value={value}
      onChange={onChange}
      options={options.map((o) => ({
        value: o.value,
        label: (
          <>
            {o.label} {o.count !== undefined && <span className={styles.count}>{o.count}</span>}
          </>
        ),
      }))}
    />
  );
}
