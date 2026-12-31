import type { ReactNode } from "react";

import type { Cell } from "./api";
import styles from "./query.module.css";

const ID = /_uuid$/;
const ID_SHOWN = 8;
const MOST_DIGITS = 4;

export function numberText(value: number): string {
  const said = value.toLocaleString("en-US", { maximumFractionDigits: MOST_DIGITS });
  return said === "-0" ? "0" : said;
}

export function cellText(column: string, value: Cell): ReactNode {
  if (value === null || value === "") return <span className={styles.faint}>—</span>;
  if (typeof value === "number") return numberText(value);
  if (ID.test(column) && value.length > ID_SHOWN) {
    return (
      <span className={styles.code} title={value}>
        {value.slice(0, ID_SHOWN)}…
      </span>
    );
  }
  return value;
}
