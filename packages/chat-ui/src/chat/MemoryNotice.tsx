"use client";

import { errorText, Icon } from "@atlas/ui";
import { useState, type ReactNode } from "react";

import { useAtlasHttp } from "../client";
import type { MemoryArtifact } from "../lib/events";
import styles from "./chat.module.css";

type UndoState = { kind: "idle" } | { kind: "busy" } | { kind: "undone" } | { kind: "failed"; message: ReactNode };

export function MemoryNotice({ memory }: { memory: MemoryArtifact }) {
  const http = useAtlasHttp();
  const [state, setState] = useState<UndoState>({ kind: "idle" });
  const saved = memory.action === "saved";
  const removed = memory.removed.map((n) => `#${n}`).join("、");

  async function undo() {
    if (!memory.revision) return;
    setState({ kind: "busy" });
    try {
      await http.post(`/v1/memories/revisions/${memory.revision}/undo`);
      setState({ kind: "undone" });
    } catch (e) {
      setState({ kind: "failed", message: errorText(e) });
    }
  }

  return (
    <div className={styles.memoryNotice} role="status">
      <Icon name="brain" size={14} className={styles.memoryIcon} />
      <span className={styles.memoryText}>
        {saved ? `已记住 #${memory.number}` : `已遗忘 ${removed}`}
        {saved && memory.content ? <span className={styles.memoryContent}>「{memory.content}」</span> : null}
      </span>
      {saved && memory.removed.length > 0 && <span className={styles.memoryMeta}>取代了 {removed}</span>}
      {memory.topic && <span className={styles.memoryMeta}>{memory.topic}</span>}
      {memory.revision && state.kind !== "undone" && (
        <button type="button" className={styles.memoryUndo} onClick={undo} disabled={state.kind === "busy"}>
          {state.kind === "busy" ? "撤销中…" : "撤销"}
        </button>
      )}
      {state.kind === "undone" && <span className={styles.memoryMeta}>已撤销</span>}
      {state.kind === "failed" && <span className={styles.memoryError}>{state.message}</span>}
    </div>
  );
}
