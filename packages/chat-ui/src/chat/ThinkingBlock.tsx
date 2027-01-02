"use client";

import { Icon } from "@atlas/ui";
import { useEffect, useRef } from "react";

import { t } from "../i18n";
import { useElapsed } from "../lib/elapsed";
import { thinkingDuration } from "../lib/format";
import { useProgressText, type Progress } from "../lib/progress";
import type { ThinkingBlock as Block } from "../lib/run-reducer";
import styles from "./chat.module.css";
import { useUnfolded } from "./unfolded";

const seconds = (ms: number) => Math.floor(ms / 1000);

export function ThinkingBlock({ id, block, live }: { id: string; block: Block; live: boolean }) {
  const active = live && block.active;
  const elapsed = useElapsed(block.startedAtMs, active);
  const hasText = block.text.trim().length > 0;
  const [open, toggle] = useUnfolded(id, active);
  const bodyRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = bodyRef.current;
    if (el && active) el.scrollTop = el.scrollHeight;
  }, [block.text, active, open]);

  const title = active ? t("thinking.activeFor", { elapsed: seconds(elapsed) }) : t("thinking.done", { duration: thinkingDuration(block.durationMs) });
  const icon = active ? <span className={styles.spin} /> : <Icon name="spark" size={14} />;
  if (!hasText) {
    return (
      <div className={styles.thinking}>
        <div className={styles.thinkingHead} title={block.redacted ? t("thinking.redacted") : undefined}>
          {icon}
          <span>{title}</span>
        </div>
      </div>
    );
  }
  return (
    <div className={styles.thinking}>
      <button type="button" className={styles.thinkingHead} aria-expanded={open} onClick={toggle}>
        {icon}
        <span>{title}</span>
        <Icon name={open ? "down" : "right"} size={13} style={{ color: "var(--fg-4)", flex: "none" }} />
      </button>
      {open && (
        <div ref={bodyRef} className={styles.thinkingBody}>
          {block.text}
        </div>
      )}
    </div>
  );
}

export function ProgressLine({ progress }: { progress: Progress }) {
  const text = useProgressText(progress);
  if (!text) return <span className={styles.cursor} aria-hidden="true" />;
  return (
    <div className={styles.thinkingWait} role="status">
      <span className={styles.spin} />
      <span>{text}</span>
    </div>
  );
}
