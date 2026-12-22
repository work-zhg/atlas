"use client";

import { Empty } from "antd";
import Link from "next/link";
import type { ReactNode } from "react";

import styles from "./ui.module.css";

/** 卡片网格：列宽、间距全平台一致。 */
export function CardGrid({ children }: { children: ReactNode }) {
  return <div className={styles.grid}>{children}</div>;
}

export interface ItemCardProps {
  icon?: ReactNode;
  title: ReactNode;
  tags?: ReactNode;
  /** 标题下一行小字：标识、作者 */
  sub?: ReactNode;
  /** 说明，最多两行 */
  desc?: ReactNode;
  /** 说明和底部之间的内容：标签、进度 */
  children?: ReactNode;
  /** 底部左边：数量、时间 */
  foot?: ReactNode;
  /** 底部右边：按钮，或 RowActions */
  actions?: ReactNode;
  /** 点整张卡片去哪；按钮照常能点 */
  href?: string;
  onOpen?: () => void;
  /** 停用、归档：弱化显示 */
  muted?: boolean;
}

/** 卡片列表里的一张。 */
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

/** 整个列表是空的（不是筛选没结果）：说清为什么空，给出下一步。 */
export function EmptyState({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={children} style={{ padding: "48px 0" }}>
      {action}
    </Empty>
  );
}
