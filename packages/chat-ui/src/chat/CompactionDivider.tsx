"use client";

import { Icon } from "@atlas/ui";
import { Alert } from "antd";
import { useState } from "react";

import { compactNumber } from "../lib/format";
import type { CompactionMark } from "../lib/run-reducer";
import styles from "./chat.module.css";

export function CompactionDivider({ mark }: { mark: CompactionMark }) {
  const [open, setOpen] = useState(false);

  if (mark.variant === "cleared") {
    return (
      <div style={{ maxWidth: 820, margin: "0 auto var(--s-6)", padding: "0 var(--s-6)" }}>
        <div className={styles.compaction}>
          <Icon name="layers" size={13} />
          <span>
            {mark.reason === "idle" ? "距上次回复较久，" : "上下文较满，"}已清除 {mark.cleared ?? 0}{" "}
            个较早的工具结果（约 {compactNumber(mark.tokensFreed ?? 0)} tokens）；模型需要时会重新获取
          </span>
        </div>
      </div>
    );
  }

  return (
    <div style={{ maxWidth: 820, margin: "0 auto var(--s-6)", padding: "0 var(--s-6)" }}>
      <div className={styles.compaction}>
        <Icon name="layers" size={13} />
        {mark.degraded ? (
          <span>早期 {mark.messagesSummarized} 条消息已截断（摘要生成失败）</span>
        ) : (
          <span>
            {mark.reason === "overflow" ? "上下文超出模型上限，" : ""}早期 {mark.messagesSummarized}{" "}
            条消息已压缩为摘要（{compactNumber(mark.tokensBefore)} → {compactNumber(mark.tokensAfter)}{" "}
            tokens）
            {mark.restoredFiles && mark.restoredFiles.length > 0 && (
              <>，已重新附上 {mark.restoredFiles.length} 个正在处理的文件</>
            )}
          </span>
        )}
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          style={{
            background: "none",
            border: "none",
            color: "var(--primary-text)",
            cursor: "pointer",
            fontSize: 11.5,
            padding: 0,
          }}
        >
          {open ? "收起" : "查看摘要"}
        </button>
      </div>

      {open && (
        <Alert
          type={mark.degraded ? "warning" : "info"}
          style={{ marginTop: "var(--s-3)" }}
          message={
            <span style={{ fontSize: 12.5, whiteSpace: "pre-wrap" }}>
              {mark.summary || "（无摘要内容）"}
            </span>
          }
        />
      )}

      {open && !mark.degraded && (
        <p style={{ fontSize: 11, color: "var(--fg-3)", marginTop: 6 }}>
          原始消息仍完整保留，向上滚动可以看到。摘要只影响模型看到的内容。
          {mark.restoredFiles && mark.restoredFiles.length > 0 && (
            <> 重新附上的文件：{mark.restoredFiles.join("、")}</>
          )}
        </p>
      )}
    </div>
  );
}
