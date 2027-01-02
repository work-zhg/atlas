"use client";

import { ErrorBox, errorText, Icon } from "@atlas/ui";
import { App as AntdApp, Button, Input } from "antd";
import { useState } from "react";

import { type Description, type Score, useDescriptionActions } from "@/api/descriptions";
import { Spinner } from "@/components/flow/Flow";
import { t } from "@/i18n";
import styles from "./descriptions.module.css";
import { progressText } from "./progress";
import { QuestionsModal } from "./QuestionsModal";

interface DescriptionBoxProps {
  result: Description | undefined;
  error?: unknown;
  text: string;
  original?: string;
  adopted: string;
  onSave: (text: string) => Promise<unknown>;
  onRetry: () => void;
}

export function DescriptionBox({ result, error, text, original = "", adopted, onSave, onRetry }: DescriptionBoxProps) {
  const { message } = AntdApp.useApp();
  const [editing, setEditing] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [asking, setAsking] = useState(false);
  const actions = useDescriptionActions(result?.id ?? "");
  const limit = result?.limit ?? Infinity;

  const failed = (e: unknown) => void message.error(errorText(e as Error));
  const save = async (said: string, done?: string) => {
    setSaving(true);
    try {
      await onSave(said);
      setEditing(null);
      if (done) message.success(done);
    } catch (e) {
      failed(e);
    } finally {
      setSaving(false);
    }
  };

  if (editing !== null)
    return (
      <Editor
        text={editing}
        original={original}
        limit={limit}
        saving={saving}
        onChange={setEditing}
        onCancel={() => setEditing(null)}
        onSave={() => void save(editing.trim())}
      />
    );

  const current = <Wording text={text} original={original} limit={limit} />;
  const ownEdit = <a onClick={() => setEditing(result?.suggestion?.text ?? text)}>{t("description.editMyself")}</a>;
  if (!result)
    return (
      <>
        {current}
        <div className={styles.actions}>{error ? <ErrorBox error={error} onRetry={onRetry} /> : <Spinner />}</div>
      </>
    );

  if (saving || (result.progress && result.progress.step !== "suggesting"))
    return (
      <>
        {current}
        <div className={styles.actions}>
          <Spinner />
          <span>{result.progress ? progressText(result.progress) : t("description.testing")}</span>
        </div>
      </>
    );

  if (!result.score)
    return (
      <>
        {current}
        <div className={styles.actions}>
          <span className={styles.grow}>
            {t("description.notTested", { reason: result.problem?.message })}
          </span>
          {ownEdit}
          <Button onClick={onRetry}>{t("common.retry")}</Button>
        </div>
      </>
    );

  const questions = <a onClick={() => setAsking(true)}>{t("description.viewQuestions")}</a>;
  const modal = asking && result.id && (
    <QuestionsModal id={result.id} name={result.name} onClose={() => setAsking(false)} />
  );

  if (result.suggestion) {
    const { text: said, score } = result.suggestion;
    return (
      <>
        <div className={styles.pair}>
          <div>
            <div className={styles.label}>{t("description.current")}</div>
            {current}
            <ScoreLine score={result.score} />
          </div>
          <div data-better>
            <div className={styles.label}>{t("description.suggestion")}</div>
            <Wording text={said} original={original} limit={limit} marked />
            <ScoreLine score={score} />
          </div>
        </div>
        <div className={styles.actions}>
          <Button type="primary" ghost loading={saving} onClick={() => void save(said, adopted)}>
            {t("description.adopt")}
          </Button>
          {ownEdit}
          <a onClick={() => actions.dismiss.mutate(undefined, { onError: failed })}>{t("description.dismiss")}</a>
          <span className={styles.grow} />
          {questions}
        </div>
        {modal}
      </>
    );
  }

  const suggesting = actions.suggest.isPending || result.progress?.step === "suggesting";
  return (
    <>
      {current}
      <div className={styles.actions}>
        <ScoreLine score={result.score} />
        {result.suggestion_state === "no_better" && <span className={styles.label}>{t("description.noBetter")}</span>}
        <span className={styles.grow} />
        {suggesting ? (
          <>
            <Spinner />
            <span>{result.progress ? progressText(result.progress) : t("description.writing")}</span>
          </>
        ) : (
          <>
            {questions}
            {ownEdit}
            <Button onClick={() => actions.suggest.mutate(undefined, { onError: failed })}>{t("description.suggest")}</Button>
          </>
        )}
      </div>
      {modal}
    </>
  );
}

export function ScoreLine({ score }: { score: Score }) {
  return (
    <div className={styles.score} data-good={score.good || undefined}>
      <Icon name={score.good ? "check" : "alert"} size={14} />
      {score.wrong > 0
        ? t("description.someWrong", { count: score.total, wrong: score.wrong })
        : t("description.allRight", { count: score.total })}
    </div>
  );
}

interface WordingProps {
  text: string;
  original?: string;
  limit: number;
  marked?: boolean;
}

export function Wording({ text, original = "", limit, marked }: WordingProps) {
  const read = text.slice(0, limit);
  const rest = original.slice(0, Math.max(0, limit - text.length));
  const total = text.length + original.length;
  return (
    <>
      <div className={styles.text}>
        {total === 0 && <span className={styles.unread}>{t("common.noDescription")}</span>}
        {marked && original ? <mark>{read}</mark> : read}
        {rest}
        <span className={styles.unread}>
          {text.slice(limit)}
          {original.slice(rest.length)}
        </span>
      </div>
      {total > limit && !marked && (
        <div className={styles.over}>{t("description.tooLong", { count: total, limit })}</div>
      )}
    </>
  );
}

interface EditorProps {
  text: string;
  original: string;
  limit: number;
  saving: boolean;
  onChange: (text: string) => void;
  onCancel: () => void;
  onSave: () => void;
}

function Editor({ text, original, limit, saving, onChange, onCancel, onSave }: EditorProps) {
  const over = text.length > limit;
  const bad = over || (!text.trim() && !original);
  return (
    <>
      <Input.TextArea
        autoFocus
        rows={5}
        value={text}
        aria-label={t("common.description")}
        onChange={(e) => onChange(e.target.value)}
      />
      {original && (
        <div className={styles.original}>
          <div className={styles.label}>{t("description.original")}</div>
          <Wording text="" original={original} limit={Math.max(0, limit - text.length)} />
        </div>
      )}
      <div className={styles.actions}>
        <span className={styles.label} data-over={over || undefined}>
          {t("description.length", { length: text.length, limit })}
        </span>
        <span className={styles.grow} />
        <Button disabled={saving} onClick={onCancel}>
          {t("common.cancel")}
        </Button>
        <Button type="primary" disabled={bad} loading={saving} onClick={onSave}>
          {t("description.saveAndTest")}
        </Button>
      </div>
    </>
  );
}
