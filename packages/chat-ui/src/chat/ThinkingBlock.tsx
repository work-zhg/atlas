"use client";

import { Icon } from "@atlas/ui";
import { useEffect, useRef, useState } from "react";

import { useElapsed } from "../lib/elapsed";
import { thinkingDuration } from "../lib/format";
import type { ThinkingBlock as Block } from "../lib/run-reducer";
import styles from "./chat.module.css";

const seconds = (ms: number) => Math.floor(ms / 1000);

export function ThinkingBlock({ block, live }: { block: Block; live: boolean }) {
  const active = live && block.active;
  const elapsed = useElapsed(block.startedAtMs, active);
  const hasText = block.text.trim().length > 0;
  const [open, setOpen] = useState(active);
  const touched = useRef(false);
  useEffect(() => {
    if (!touched.current) setOpen(active);
  }, [active]);
  const bodyRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = bodyRef.current;
    if (el && active) el.scrollTop = el.scrollHeight;
  }, [block.text, active, open]);

  const title = active ? `正在思考… ${seconds(elapsed)} 秒` : `已思考 ${thinkingDuration(block.durationMs)}`;
  const icon = active ? <span className={styles.spin} /> : <Icon name="spark" size={14} />;
  if (!hasText) {
    return (
      <div className={styles.thinking}>
        <div className={styles.thinkingHead} title={block.redacted ? "这个模型没有返回思考内容" : undefined}>
          {icon}
          <span>{title}</span>
        </div>
      </div>
    );
  }
  return (
    <div className={styles.thinking}>
      <button
        type="button"
        className={styles.thinkingHead}
        aria-expanded={open}
        onClick={() => {
          touched.current = true;
          setOpen((o) => !o);
        }}
      >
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

export function ThinkingWait({ sinceMs, thinkingOff }: { sinceMs: number; thinkingOff: boolean }) {
  const secs = seconds(useElapsed(sinceMs, true));
  return (
    <div className={styles.thinkingWait} role="status">
      <span className={styles.spin} />
      <span>
        {thinkingOff ? "正在生成…" : "正在思考…"}
        {secs >= 1 ? ` ${secs} 秒` : ""}
      </span>
    </div>
  );
}
