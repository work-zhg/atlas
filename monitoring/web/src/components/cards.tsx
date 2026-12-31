"use client";

import type { Column, RuleDef, RuleNoteOut } from "@atlas/api-types/monitoring";
import { DataTable } from "@atlas/ui";
import { Card, Checkbox, Collapse, Form, Input, Select, Tag } from "antd";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";
import { givenTitle, unitOf, withColumn } from "@/lib/rule";

import styles from "./biz.module.css";

interface CardProps {
  definition: RuleDef;
  onChange: (next: RuleDef) => void;
}

const TITLE_MOST = 60;
const UNIT_MOST = 12;

export function ColumnsCard({ definition, ran, onChange }: CardProps & { ran: boolean }) {
  const columns = [...definition.columns.filter((c) => c.kind === "text"), ...definition.columns.filter((c) => c.kind === "number")];
  return (
    <Card title={t("result.columns")}>
      {!ran ? (
        <span className={styles.sub}>{t("result.runToShow")}</span>
      ) : (
        <DataTable<Column>
          inset
          rowKey="name"
          dataSource={columns}
          empty={t("result.noColumns")}
          columns={[
            { title: t("result.column"), render: (_, c) => <span className={styles.code}>{c.name}</span> },
            { title: t("result.use"), width: 88, render: (_, c) => (c.kind === "number" ? <Tag color="processing">{t("result.number")}</Tag> : <Tag>{t("alert.object")}</Tag>) },
            {
              title: t("common.displayName"),
              render: (_, c) => (
                <Input
                  size="small"
                  value={c.title ?? givenTitle(c)}
                  maxLength={TITLE_MOST}
                  placeholder={givenTitle(c) || c.name}
                  aria-label={t("result.titleOf", { name: c.name })}
                  onChange={(e) => onChange(withColumn(definition, c.name, { title: e.target.value }))}
                />
              ),
            },
            {
              title: t("result.unit"),
              width: 100,
              render: (_, c) =>
                c.kind === "number" ? (
                  <Input
                    size="small"
                    value={unitOf(c)}
                    maxLength={UNIT_MOST}
                    aria-label={t("result.unitOf", { name: c.name })}
                    onChange={(e) => onChange(withColumn(definition, c.name, { unit: e.target.value }))}
                  />
                ) : (
                  "—"
                ),
            },
          ]}
        />
      )}
    </Card>
  );
}

export function AdvancedCard({ definition, onChange }: CardProps) {
  const { data: me } = useMe();
  return (
    <Collapse
      items={[
        {
          key: "more",
          label: t("common.advancedSettings"),
          children: (
            <Form layout="vertical" component="div">
              <div className={styles.two}>
                <Form.Item label={t("rule.remind")} extra={t("rule.remindNote")}>
                  <Select
                    value={definition.remind}
                    onChange={(remind) => onChange({ ...definition, remind })}
                    aria-label={t("rule.remind")}
                    options={[
                      { value: "daily", label: t("remind.daily") },
                      { value: "never", label: t("remind.never") },
                    ]}
                  />
                </Form.Item>
                <Form.Item label={t("rule.window")}>
                  <Select
                    value={definition.window}
                    onChange={(window) => onChange({ ...definition, window })}
                    aria-label={t("rule.window")}
                    options={[
                      { value: "anytime", label: t("window.anytime") },
                      { value: "daytime", label: me?.notify_hours },
                    ]}
                  />
                </Form.Item>
              </div>
              <Checkbox checked={definition.tell_recovery} onChange={(e) => onChange({ ...definition, tell_recovery: e.target.checked })}>
                {t("rule.tellRecovery")}
              </Checkbox>
            </Form>
          ),
        },
      ]}
    />
  );
}

export function NoteCard({ note }: { note: RuleNoteOut | null }) {
  return (
    <Card title={t("preview.message")}>
      {note ? (
        <>
          <div className={styles.message}>
            <b>{note.title}</b>
            {note.body}
          </div>
          <div className={styles.sendTo}>{note.channels.length ? t("preview.sendTo", { who: note.channels.join(t("common.listSeparator")) }) : t("preview.sendToNone")}</div>
        </>
      ) : (
        <span className={styles.sub}>{t("preview.fillFirst")}</span>
      )}
    </Card>
  );
}
