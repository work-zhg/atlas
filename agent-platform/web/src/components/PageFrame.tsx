import type { CSSProperties, ReactNode } from "react";

import styles from "./page-frame.module.css";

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
