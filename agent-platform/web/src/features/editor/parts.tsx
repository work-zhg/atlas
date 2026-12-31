"use client";

import { Icon } from "@atlas/ui";
import type { ReactNode } from "react";

import styles from "./studio.module.css";

export function Group({
  title,
  summary,
  open,
  onToggle,
  children,
}: {
  title: string;
  summary?: ReactNode;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <section className={`${styles.group} ${open ? styles.open : ""}`}>
      <button type="button" className={styles.groupHead} onClick={onToggle} aria-expanded={open}>
        <Icon name="right" size={14} className={styles.chev} />
        <h3>{title}</h3>
        {summary !== undefined && <span className={styles.groupSum}>{summary}</span>}
      </button>
      {open && <div className={styles.groupBody}>{children}</div>}
    </section>
  );
}

export function Choice({
  checked,
  title,
  desc,
  disabled,
  onClick,
  children,
}: {
  checked: boolean;
  title: string;
  desc?: string;
  disabled?: boolean;
  onClick: () => void;
  children?: ReactNode;
}) {
  return (
    <div
      role="radio"
      aria-checked={checked}
      tabIndex={disabled ? -1 : 0}
      className={styles.choice}
      onClick={disabled ? undefined : onClick}
      onKeyDown={(e) => !disabled && (e.key === "Enter" || e.key === " ") && onClick()}
      style={disabled ? { cursor: "not-allowed", opacity: 0.6 } : undefined}
    >
      <span className={styles.radio} />
      <div className={styles.choiceText}>
        <b>{title}</b>
        {desc && <div>{desc}</div>}
        {children}
      </div>
    </div>
  );
}
