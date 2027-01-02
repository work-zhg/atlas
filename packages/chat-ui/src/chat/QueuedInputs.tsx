"use client";

import { errorText } from "@atlas/ui";
import { Alert, Button, Input } from "antd";
import { useState, type ReactNode } from "react";

import type { PendingInput } from "../api/types";
import { t } from "../i18n";
import { refsOf, textOf, type WaitsFor } from "../lib/conversation";
import { ReferenceChip } from "../references/ReferenceChip";
import styles from "./chat.module.css";
import type { Interjection } from "./useInterjection";

interface Props {
  interjection: Interjection;
  waitsFor?: WaitsFor;
}

function whenHandled(waitsFor: WaitsFor | undefined): string {
  if (!waitsFor) return t("input.afterStep");
  return waitsFor === "answer" ? t("input.afterAnswer") : t("input.afterDecision");
}

export function QueuedInputs({ interjection, waitsFor }: Props) {
  const { waiting, returned, error, clearError } = interjection;
  if (!waiting.length && !returned.length && !error) return null;
  return (
    <div className={styles.queue} role="group" aria-label={t("input.queue")}>
      {returned.length > 0 && (
        <Group title={t("input.unsentCount", { count: returned.length })}>
          {returned.map((one) => (
            <Returned key={one.id} input={one} interjection={interjection} />
          ))}
        </Group>
      )}
      {waiting.length > 0 && (
        <Group title={t("input.waitingCount", { count: waiting.length })} when={whenHandled(waitsFor)} held={Boolean(waitsFor)}>
          {waiting.map((one) => (
            <Waiting key={one.id} input={one} interjection={interjection} />
          ))}
        </Group>
      )}
      {Boolean(error) && <Alert type="warning" showIcon closable message={errorText(error)} onClose={clearError} />}
    </div>
  );
}

function Group({ title, when, held = false, children }: { title: string; when?: string; held?: boolean; children: ReactNode }) {
  return (
    <div className={styles.queueGroup}>
      <div className={styles.queueHead}>
        <b>{title}</b>
        {when && <span className={held ? styles.queueHeld : undefined}>· {when}</span>}
      </div>
      {children}
    </div>
  );
}

function Said({ input }: { input: PendingInput }) {
  const text = textOf(input.content);
  const refs = refsOf(input.content);
  return (
    <div className={styles.queueText} title={text}>
      {refs.map((r) => (
        <ReferenceChip key={`${r.system}|${r.item}|${r.quote ?? ""}`} value={r} />
      ))}
      <span>{text}</span>
    </div>
  );
}

interface ActProps {
  label: string;
  title?: string;
  strong?: boolean;
  disabled?: boolean;
  run: () => Promise<void>;
}

function Act({ label, title, strong = false, disabled, run }: ActProps) {
  const [busy, setBusy] = useState(false);
  const act = async () => {
    setBusy(true);
    await run();
    setBusy(false);
  };
  return (
    <Button size="small" type={strong ? "default" : "text"} title={title} disabled={disabled} loading={busy} onClick={() => void act()}>
      {label}
    </Button>
  );
}

function Waiting({ input, interjection }: { input: PendingInput; interjection: Interjection }) {
  const [draft, setDraft] = useState<string>();
  const [saving, setSaving] = useState(false);
  const stopping = Boolean(interjection.sendingNow);

  const save = async () => {
    const text = draft?.trim();
    if (!text) return;
    setSaving(true);
    await interjection.change(input, text);
    setSaving(false);
    setDraft(undefined);
  };

  if (draft !== undefined) {
    return (
      <div className={styles.queueItem}>
        <Input.TextArea
          autoFocus
          autoSize={{ minRows: 1, maxRows: 6 }}
          value={draft}
          aria-label={t("input.edit")}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === "Escape") {
              e.stopPropagation();
              setDraft(undefined);
            } else if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void save();
            }
          }}
        />
        <Button size="small" type="text" onClick={() => setDraft(undefined)}>
          {t("common.cancel")}
        </Button>
        <Button size="small" type="primary" loading={saving} disabled={!draft.trim()} onClick={() => void save()}>
          {t("common.save")}
        </Button>
      </div>
    );
  }

  if (interjection.sendingNow === input.id) {
    return (
      <div className={styles.queueItem}>
        <Said input={input} />
        <span className={styles.spin} />
        <span className={styles.queueState}>{t("input.stopping")}</span>
      </div>
    );
  }

  return (
    <div className={styles.queueItem}>
      <Said input={input} />
      <Button size="small" type="text" disabled={stopping} onClick={() => setDraft(textOf(input.content))}>
        {t("input.edit")}
      </Button>
      <Act label={t("input.withdraw")} disabled={stopping} run={() => interjection.withdraw(input)} />
      <Act
        strong
        label={t("input.stopAndSend")}
        title={t("input.stopAndSendHint")}
        disabled={stopping}
        run={() => interjection.sendNow(input)}
      />
    </div>
  );
}

function Returned({ input, interjection }: { input: PendingInput; interjection: Interjection }) {
  return (
    <div className={styles.queueItem}>
      <Said input={input} />
      <Act label={t("common.delete")} run={() => interjection.withdraw(input)} />
      <Act label={t("common.edit")} run={() => interjection.takeBack(input)} />
      <Act strong label={t("common.send")} run={() => interjection.resend(input)} />
    </div>
  );
}
