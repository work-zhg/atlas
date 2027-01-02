"use client";

import { DataTable, ErrorBox, errorText, Icon } from "@atlas/ui";
import { App as AntdApp, Button, Input, Modal, Select } from "antd";
import { useState } from "react";

import { type TestAnswer, type TestQuestion, useDescription, useDescriptionActions } from "@/api/descriptions";
import { Spinner } from "@/components/flow/Flow";
import { t } from "@/i18n";
import styles from "./descriptions.module.css";

const YES_NO = [
  { value: true, label: t("description.yes") },
  { value: false, label: t("description.no") },
];

export function QuestionsModal({ id, name, onClose }: { id: string; name: string; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const q = useDescription(id);
  const actions = useDescriptionActions(id);
  const [adding, setAdding] = useState("");
  const [touched, setTouched] = useState(false);
  const found = q.data;
  const rows = found?.questions ?? [];
  const busy = !!found?.progress || actions.suggest.isPending;

  const failed = (e: unknown) => void message.error(errorText(e as Error));
  const change = (one: { id?: string; text?: string; should_use: boolean }, done?: () => void) =>
    actions.questions.mutate([one], {
      onSuccess: () => {
        setTouched(true);
        done?.();
      },
      onError: failed,
    });
  const add = () => change({ text: adding.trim(), should_use: true }, () => setAdding(""));
  const rewrite = () => actions.suggest.mutate(undefined, { onSuccess: () => setTouched(false), onError: failed });

  return (
    <Modal
      open
      width={1000}
      title={t("description.questionsOf", { name })}
      onCancel={onClose}
      footer={[
        <Button key="close" onClick={onClose}>
          {t("common.close")}
        </Button>,
        (touched || busy) && (
          <Button key="rewrite" type="primary" loading={busy} onClick={rewrite}>
            {busy ? t("description.testing") : t("description.rewrite")}
          </Button>
        ),
      ]}
    >
      <p className={styles.intro}>{t("description.questionsIntro")}</p>
      <ErrorBox error={q.error} onRetry={() => void q.refetch()} />
      <DataTable<TestQuestion>
        inset
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        columns={[
          { title: t("description.question"), dataIndex: "text" },
          {
            title: t("description.shouldUse"),
            width: 110,
            render: (_, one) => (
              <Select
                size="small"
                style={{ width: 76 }}
                value={one.should_use}
                disabled={actions.questions.isPending}
                options={YES_NO}
                onChange={(should_use) => change({ id: one.id, should_use })}
              />
            ),
          },
          {
            title: t("description.byCurrent"),
            width: 210,
            render: (_, one) => <Answer answer={one.current} name={name} busy={busy} />,
          },
          ...(found?.suggestion
            ? [
                {
                  title: t("description.bySuggestion"),
                  width: 210,
                  render: (_: unknown, one: TestQuestion) => <Answer answer={one.suggested} name={name} busy={busy} />,
                },
              ]
            : []),
        ]}
      />
      <div className={styles.addRow}>
        <Input
          value={adding}
          maxLength={200}
          placeholder={t("description.addHint")}
          onChange={(e) => setAdding(e.target.value)}
          onPressEnter={() => adding.trim() && add()}
        />
        <Button disabled={!adding.trim()} loading={actions.questions.isPending} onClick={add}>
          {t("common.add")}
        </Button>
      </div>
    </Modal>
  );
}

function Answer({ answer, name, busy }: { answer: TestAnswer | null; name: string; busy: boolean }) {
  if (!answer) return busy ? <Spinner /> : <span className={styles.label}>{t("description.untested")}</span>;
  const others = answer.picked.filter((one) => one !== name);
  return (
    <span className={styles.answer} data-right={answer.right || undefined}>
      <Icon name={answer.right ? "check" : "x"} size={14} />
      {answer.used
        ? t("description.used")
        : others.length > 0
          ? t("description.usedOther", { names: others.join(t("common.listSeparator")) })
          : t("description.usedNothing")}
    </span>
  );
}
