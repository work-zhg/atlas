"use client";

import { errorText, Icon } from "@atlas/ui";
import { Alert, Button, Input } from "antd";
import { useState } from "react";

import type { PendingInput } from "../api/types";
import { t } from "../i18n";
import { refsOf, textOf } from "../lib/conversation";
import { ReferenceChip } from "../references/ReferenceChip";
import styles from "./chat.module.css";
import type { Interjection } from "./useInterjection";

interface Props {
  interjection: Interjection;
  needsDecision: boolean;
}

export function QueuedInputs({ interjection, needsDecision }: Props) {
  const { waiting, returned, error, clearError } = interjection;
  if (!waiting.length && !returned.length && !error) return null;
  return (
    <div className={styles.queue} aria-label={t("input.queue")}>
      {waiting.length > 0 && needsDecision && (
        <div className={styles.queueHint}>
          <Icon name="alert" size={13} />
          {t("input.decideFirst")}
        </div>
      )}
      {waiting.map((one) => (
        <Waiting key={one.id} input={one} interjection={interjection} />
      ))}
      {returned.map((one) => (
        <Returned key={one.id} input={one} interjection={interjection} />
      ))}
      {Boolean(error) && <Alert type="warning" showIcon closable message={errorText(error)} onClose={clearError} />}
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

function Waiting({ input, interjection }: { input: PendingInput; interjection: Interjection }) {
  const [draft, setDraft] = useState<string>();
  const [saving, setSaving] = useState(false);
  const stopping = interjection.sendingNow === input.id;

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
        <Button size="small" onClick={() => setDraft(undefined)}>
          {t("common.cancel")}
        </Button>
        <Button size="small" type="primary" loading={saving} disabled={!draft.trim()} onClick={() => void save()}>
          {t("common.save")}
        </Button>
      </div>
    );
  }

  return (
    <div className={styles.queueItem}>
      <span className={styles.queueState}>{stopping ? t("input.stopping") : t("input.waiting")}</span>
      <Said input={input} />
      <Button size="small" type="text" disabled={stopping} onClick={() => setDraft(textOf(input.content))}>
        {t("input.edit")}
      </Button>
      <Button size="small" type="text" disabled={stopping} onClick={() => void interjection.withdraw(input)}>
        {t("input.withdraw")}
      </Button>
      <Button
        size="small"
        loading={stopping}
        disabled={Boolean(interjection.sendingNow)}
        onClick={() => void interjection.sendNow(input)}
      >
        {t("input.sendNow")}
      </Button>
    </div>
  );
}

function Returned({ input, interjection }: { input: PendingInput; interjection: Interjection }) {
  return (
    <div className={styles.queueItem}>
      <span className={styles.queueState}>{t("input.notSent")}</span>
      <Said input={input} />
      <Button size="small" type="text" onClick={() => void interjection.withdraw(input)}>
        {t("common.delete")}
      </Button>
      <Button size="small" onClick={() => void interjection.takeBack(input)}>
        {t("input.putBack")}
      </Button>
    </div>
  );
}
