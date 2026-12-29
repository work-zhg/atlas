"use client";

import { Icon } from "@atlas/ui";
import { Alert } from "antd";
import { useState } from "react";

import { t } from "../i18n";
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
            {t("compaction.cleared", { why: mark.reason === "idle" ? t("compaction.idle") : t("compaction.nearlyFull"), count: mark.cleared ?? 0, tokens: compactNumber(mark.tokensFreed ?? 0) })}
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
          <span>{t("compaction.truncated", { count: mark.messagesSummarized })}</span>
        ) : (
          <span>
            {t("compaction.summarized", { why: mark.reason === "overflow" ? t("compaction.overflow") : "", count: mark.messagesSummarized, before: compactNumber(mark.tokensBefore), after: compactNumber(mark.tokensAfter) })}
            {mark.restoredFiles && mark.restoredFiles.length > 0 && (
              <>{t("compaction.restored", { count: mark.restoredFiles.length })}</>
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
          {open ? t("common.collapse") : t("compaction.viewSummary")}
        </button>
      </div>

      {open && (
        <Alert
          type={mark.degraded ? "warning" : "info"}
          style={{ marginTop: "var(--s-3)" }}
          message={
            <span style={{ fontSize: 12.5, whiteSpace: "pre-wrap" }}>
              {mark.summary || t("compaction.noSummary")}
            </span>
          }
        />
      )}

      {open && !mark.degraded && (
        <p style={{ fontSize: 11, color: "var(--fg-3)", marginTop: 6 }}>
          {t("compaction.note")}
          {mark.restoredFiles && mark.restoredFiles.length > 0 && (
            <> {t("compaction.restoredFiles", { files: mark.restoredFiles.join(t("common.listSeparator")) })}</>
          )}
        </p>
      )}
    </div>
  );
}
