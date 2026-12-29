"use client";

import { Input, type InputProps, Segmented } from "antd";
import Link from "next/link";
import type { ReactNode } from "react";

import { t } from "./i18n";
import { BackGlyph, SearchGlyph } from "./glyphs";
import styles from "./ui.module.css";

export interface PageHeadProps {
  title: ReactNode;
  tags?: ReactNode;
  sub?: ReactNode;
  extra?: ReactNode;
  back?: string;
  icon?: ReactNode;
}

export function PageHead({ title, tags, sub, extra, back, icon }: PageHeadProps) {
  return (
    <div className={styles.head}>
      {back && (
        <Link href={back} aria-label={t("common.back")} className={styles.back}>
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

export function ListToolbar({ children, extra }: { children?: ReactNode; extra?: ReactNode }) {
  return (
    <div className={styles.toolbar}>
      {children}
      {extra && <div className={styles.toolbarExtra}>{extra}</div>}
    </div>
  );
}

export function SearchInput({
  value,
  onChange,
  width = 260,
  ...rest
}: { value: string; onChange: (value: string) => void; width?: number | string } & Omit<InputProps, "value" | "onChange" | "width">) {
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
