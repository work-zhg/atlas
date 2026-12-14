"use client";

/**
 * 模型的思考：进行中「正在思考… N 秒」，结束后「已思考 N 秒」，点开看思考内容（弱化排版）。
 * 还有等模型开口时的一行「正在思考… N 秒」（发出消息后、两步之间）。
 *
 * ★ 和步骤一样：进行中默认展开、结束自动收起 —— 用户手动点过就按用户的来。
 * ★ 没有思考正文的（加密 / 省略，只有用时）只是一行字，不能展开。
 * ★ 用时：结束后以后端给的为准；进行中的按本机时间跳秒，起点见 lib/elapsed.ts。
 */
import { useEffect, useRef, useState } from "react";

import { Icon } from "../components/Icon";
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
  // 流式时贴底：展开着看的是最新的思考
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

/**
 * 等模型开口（发出消息后、一批工具做完后）：一行「正在思考… N 秒」。
 * 关了思考的智能体说「正在生成」—— 没在思考，就不说它在思考。不到 1 秒不显示秒数，免得「0 秒」一闪。
 */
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
