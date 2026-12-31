import type { ReactNode } from "react";

import styles from "./query.module.css";

export function Workbench({ side, children }: { side: ReactNode; children: ReactNode }) {
  return (
    <div className={styles.bench}>
      <div className={styles.side}>
        <div className={styles.tools}>{side}</div>
      </div>
      <div className={styles.main}>{children}</div>
    </div>
  );
}
