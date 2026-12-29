import type { ReactNode } from "react";

import styles from "./highlight.module.css";

const SPECIAL = /[.*+?^${}()|[\]\\]/g;

export function Highlight({ text, q }: { text: string; q: string }): ReactNode {
  const words = q.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return text;
  const parts = text.split(new RegExp(`(${words.map((w) => w.replace(SPECIAL, "\\$&")).join("|")})`, "gi"));
  return parts.map((part, i) => (i % 2 ? <mark key={i} className={styles.mark}>{part}</mark> : part));
}
