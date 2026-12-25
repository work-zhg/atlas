"use client";

import { Empty } from "antd";
import Link from "next/link";
import type { ReactNode } from "react";

import styles from "./ui.module.css";

export function CardGrid({ children }: { children: ReactNode }) {
  return <div className={styles.grid}>{children}</div>;
}

export interface ItemCardProps {
  icon?: ReactNode;
  title: ReactNode;
  tags?: ReactNode;
  sub?: ReactNode;
  desc?: ReactNode;
  children?: ReactNode;
  foot?: ReactNode;
  actions?: ReactNode;
  href?: string;
  onOpen?: () => void;
  muted?: boolean;
}

export function ItemCard({ icon, title, tags, sub, desc, children, foot, actions, href, onOpen, muted }: ItemCardProps) {
  const name = href ? (
    <Link href={href} className={styles.cardLink}>
      {title}
    </Link>
  ) : onOpen ? (
    <a
      role="button"
      tabIndex={0}
      className={styles.cardLink}
      onClick={onOpen}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen())}
    >
      {title}
    </a>
  ) : (
    title
  );
  return (
    <div className={styles.card} data-open={href || onOpen ? 1 : undefined} data-muted={muted ? 1 : undefined}>
      <div className={styles.cardHead}>
        {icon && <span className={styles.cardIcon}>{icon}</span>}
        <div className={styles.cardMain}>
          <div className={styles.cardTitle}>
            {name}
            {tags}
          </div>
          {sub && <div className={styles.cardSub}>{sub}</div>}
        </div>
      </div>
      {desc !== undefined && <div className={styles.cardDesc}>{desc}</div>}
      {children}
      {(foot || actions) && (
        <div className={styles.cardFoot}>
          <div className={styles.cardFootMain}>{foot}</div>
          {actions && <div className={styles.cardActions}>{actions}</div>}
        </div>
      )}
    </div>
  );
}

export function EmptyState({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={children} style={{ padding: "48px 0" }}>
      {action}
    </Empty>
  );
}
