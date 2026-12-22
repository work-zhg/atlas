import type { CSSProperties, ReactNode } from "react";

import styles from "./page-frame.module.css";

/**
 * 管理类页面的外框：页头和筛选（head）固定在上面，内容自己滚动。
 * head 里放 @atlas/ui 的 PageHead、ListToolbar。
 */
export function PageFrame({ head, children, bodyStyle }: { head?: ReactNode; children: ReactNode; bodyStyle?: CSSProperties }) {
  return (
    <div className={styles.page}>
      {head && <header className={styles.head}>{head}</header>}
      <div className={styles.body} style={bodyStyle}>
        {children}
      </div>
    </div>
  );
}
