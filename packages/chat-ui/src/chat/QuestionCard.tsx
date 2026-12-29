"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Checkbox, Input, Radio, Tag } from "antd";
import { useState } from "react";

import { t } from "../i18n";
import { useApprovalStillPending, useDecideApproval } from "../api/runs";
import type {
  AskUserQuestionArgs,
  QuestionAnswerData,
  QuestionAnsweredData,
  QuestionSpec,
} from "../lib/events";
import type { PendingApproval } from "../lib/run-reducer";
import styles from "./chat.module.css";
import { useConversationReadOnly } from "./readOnly";

interface Props {
  approval: PendingApproval;
  waiting: boolean;
  answered?: QuestionAnsweredData;
}

interface Draft {
  selected: string[];
  other: string;
}

export function QuestionCard({ approval, waiting, answered }: Props) {
  const questions = (approval.args as AskUserQuestionArgs | undefined)?.questions ?? [];
  const readOnly = useConversationReadOnly();
  const decide = useDecideApproval();
  const [drafts, setDrafts] = useState<Draft[]>(() => questions.map(initialDraft));
  const [submitted, setSubmitted] = useState<QuestionAnswerData[] | null>(null);
  const stillPending = useApprovalStillPending(
    waiting && !submitted && !answered ? approval.runId : undefined,
    approval.approvalId,
  );
  const pending =
    waiting && !submitted && !answered && (stillPending.data === true || stillPending.isError);
  const canAnswer = pending && !readOnly;
  const closedElsewhere =
    waiting && !submitted && !answered && stillPending.isSuccess && !stillPending.data;

  const setDraft = (index: number, patch: Partial<Draft>) =>
    setDrafts((all) => all.map((d, i) => (i === index ? { ...d, ...patch } : d)));

  const submit = (skip: boolean) => {
    if (!approval.runId) return;
    const answers = drafts.map((d) =>
      skip ? { selected: [], other: null } : { selected: d.selected, other: d.other.trim() || null },
    );
    decide.mutate(
      { runId: approval.runId, approvalId: approval.approvalId, decision: "approved", answers },
      {
        onSuccess: () =>
          setSubmitted(
            answers.map((a, i) => ({
              header: questions[i]?.header ?? "",
              question: questions[i]?.question ?? "",
              ...a,
              by: a.selected.length || a.other ? "user" : "skipped",
            })),
          ),
        onError: (err) => {
          if (err instanceof ApiError && err.status === 409) void stillPending.refetch();
        },
      },
    );
  };

  const shown = answered?.answers ?? submitted;
  let status: { color: string; label: string };
  if (answered || submitted) status = { color: "success", label: t("question.answered") };
  else if (canAnswer) status = { color: "warning", label: t("question.waitingForYou") };
  else if (pending) status = { color: "warning", label: t("question.waiting") };
  else if (closedElsewhere) status = { color: "default", label: t("card.handled") };
  else if (!waiting) status = { color: "default", label: t("card.ended") };
  else status = { color: "default", label: t("card.checking") };

  return (
    <div className={`${styles.approval} ${canAnswer ? styles.approvalActive : ""}`}>
      <div className={styles.approvalHead}>
        <span className={styles.saName}>{t("question.needsYou")}</span>
        <Tag color={status.color} style={{ marginInlineEnd: 0, marginLeft: "auto" }}>
          {status.label}
        </Tag>
      </div>

      <div className={styles.saBody}>
        {shown ? (
          <AnswerList answers={shown} feedback={answered?.feedback} />
        ) : canAnswer ? (
          <>
            {questions.map((q, i) => (
              <QuestionForm
                key={i}
                spec={q}
                draft={drafts[i] ?? initialDraft(q)}
                onChange={(patch) => setDraft(i, patch)}
              />
            ))}
            <div className={styles.approvalActions}>
              <span className={styles.approvalHint}>{t("question.continueNote")}</span>
              <Button loading={decide.isPending} onClick={() => submit(true)}>
                {t("question.skip")}
              </Button>
              <Button type="primary" loading={decide.isPending} onClick={() => submit(false)}>
                {t("question.submit")}
              </Button>
            </div>
          </>
        ) : (
          questions.map((q, i) => (
            <p key={i} className={styles.questionTitle}>
              <span className={styles.questionChip}>{q.header}</span>
              {q.question}
            </p>
          ))
        )}

        {decide.isError && !submitted && (
          <Alert
            type="error"
            showIcon
            style={{ marginTop: 12 }}
            message={t("card.submitFailed")}
            description={errorText(decide.error)}
          />
        )}
      </div>
    </div>
  );
}

function initialDraft(q: QuestionSpec): Draft {
  return { selected: q.options.filter((o) => o.recommended).map((o) => o.label), other: "" };
}

function QuestionForm({
  spec,
  draft,
  onChange,
}: {
  spec: QuestionSpec;
  draft: Draft;
  onChange: (patch: Partial<Draft>) => void;
}) {
  const options = spec.options.map((o) => ({
    value: o.label,
    label: (
      <span>
        {o.label}
        {o.recommended && (
          <Tag color="processing" style={{ marginLeft: 6 }}>
            {t("question.recommended")}
          </Tag>
        )}
        {o.description && <span className={styles.questionDesc}>{o.description}</span>}
      </span>
    ),
  }));
  return (
    <div className={styles.questionItem}>
      <p className={styles.questionTitle}>
        <span className={styles.questionChip}>{spec.header}</span>
        {spec.question}
        {spec.multi_select && <span className={styles.questionDesc}>{t("question.multiSelect")}</span>}
      </p>
      {spec.multi_select ? (
        <Checkbox.Group
          className={styles.questionOptions}
          value={draft.selected}
          options={options}
          onChange={(v) => onChange({ selected: v as string[] })}
        />
      ) : (
        <Radio.Group
          className={styles.questionOptions}
          value={draft.selected[0]}
          options={options}
          onChange={(e) => onChange({ selected: [e.target.value as string], other: "" })}
        />
      )}
      <Input
        size="small"
        className={styles.questionOther}
        placeholder={t("question.other")}
        maxLength={500}
        value={draft.other}
        onChange={(e) =>
          onChange(
            spec.multi_select || !e.target.value
              ? { other: e.target.value }
              : { other: e.target.value, selected: [] },
          )
        }
      />
    </div>
  );
}

function AnswerList({
  answers,
  feedback,
}: {
  answers: QuestionAnswerData[];
  feedback?: string | null;
}) {
  if (answers.length === 0) {
    return (
      <p className={styles.saText}>
        {feedback ? t("question.freeform", { feedback }) : t("question.unanswered")}
      </p>
    );
  }
  return (
    <>
      {answers.map((a, i) => (
        <p key={i} className={styles.questionTitle}>
          <span className={styles.questionChip}>{a.header}</span>
          {answerText(a)}
        </p>
      ))}
    </>
  );
}

function answerText(a: QuestionAnswerData): string {
  if (a.by === "skipped") return t("question.leftToAgent");
  const parts = [...a.selected, ...(a.other ? [t("question.otherAnswer", { other: a.other })] : [])].join(t("common.listSeparator"));
  return a.by === "recommended" ? t("question.byRecommendation", { parts }) : parts;
}
