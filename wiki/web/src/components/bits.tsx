import { Icon } from "@atlas/ui";
import type { ReactNode } from "react";

import { lookOf, typeName } from "@/lib/kinds";
import type { FileKind } from "@/lib/types";

import styles from "./bits.module.css";

export function FileIcon({ kind, path, size = 16 }: { kind: FileKind; path: string; size?: number }) {
  const { tone, letter, icon } = lookOf(kind, path);
  const fontSize = size * (letter && letter.length > 1 ? 0.4 : 0.6);
  return (
    <span className={`${styles.file} ${styles[tone]}`} style={{ width: size, height: size, fontSize }} title={typeName(kind, path)}>
      {letter ?? <Icon name={icon ?? "file"} size={size - 1} />}
    </span>
  );
}

const SPECIAL = /[.*+?^${}()|[\]\\]/g;

export function Highlight({ text, q }: { text: string; q: string }): ReactNode {
  const words = q.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return text;
  const parts = text.split(new RegExp(`(${words.map((w) => w.replace(SPECIAL, "\\$&")).join("|")})`, "gi"));
  return parts.map((part, i) => (i % 2 ? <mark key={i}>{part}</mark> : part));
}

export function Choice<V extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value?: V;
  options: { value: V; title: string; note: string }[];
  onChange?: (value: V) => void;
}) {
  return (
    <div className={styles.choices} role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={o.value === value} className={styles.choice} onClick={() => onChange?.(o.value)}>
          <span className={styles.dot} />
          <span>
            <b>{o.title}</b>
            <span className={styles.note}>{o.note}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
