"use client";

import { Icon } from "@atlas/ui";
import { Button, Tag } from "antd";
import { useState } from "react";

import type { FileOf } from "@/api/skill-app";
import type { Check, Finding, SkillFile } from "@/api/skill-types";
import { Spinner } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { FileModal } from "./FileModal";
import styles from "./skills.module.css";
import { useCheckWords } from "./useCheckWords";

export interface Place {
  path: string;
  line?: number;
}

const placeOf = ({ path, line }: Finding) => (line > 0 ? t("draft.place", { path, line }) : path);

interface RiskCardProps {
  risk: Finding;
  number: number;
  onOpen: (at: Place) => void;
  onFix?: () => void;
  busy?: boolean;
  disabled?: boolean;
}

export function RiskCard({ risk, number, onOpen, onFix, busy, disabled }: RiskCardProps) {
  const words = useCheckWords()(risk.item);
  const open = () => onOpen({ path: risk.path, line: risk.line });
  return (
    <section className={styles.risk}>
      <div className={styles.riskHead}>
        <span className={styles.number}>{number}</span>
        <b>{words.title ?? words.name}</b>
        <a className={styles.place} onClick={open}>
          {placeOf(risk)}
        </a>
      </div>
      <p>{risk.why ?? words.consequence}</p>
      {risk.text && (
        <div className={styles.diff}>
          <div data-side="now">
            <i>{t("draft.now")}</i>
            <span>{risk.text}</span>
          </div>
          {onFix && risk.fix !== null && (
            <div data-side="better">
              <i>{t("description.suggestion")}</i>
              <span>{risk.fix || t("draft.deleteLine")}</span>
            </div>
          )}
        </div>
      )}
      {onFix && (
        <div className={styles.riskActions}>
          {busy ? (
            <>
              <Spinner />
              <span>{t("draft.rechecking")}</span>
            </>
          ) : risk.fix !== null ? (
            <>
              <Button type="primary" ghost disabled={disabled} onClick={onFix}>
                {t("draft.applyFix")}
              </Button>
              <a onClick={open}>{t("description.editMyself")}</a>
            </>
          ) : (
            <>
              <span className={styles.advice}>{words.advice}</span>
              <Button disabled={disabled} onClick={open}>
                {t("common.edit")}
              </Button>
            </>
          )}
        </div>
      )}
    </section>
  );
}

const kinds = (found: Finding[]) => [...new Set(found.map((one) => one.item))];

export function otherNote({ passed, hints, approved }: Check): string {
  return [
    t("draft.passedCount", { count: passed.length }),
    approved.length > 0 && t("draft.approvedCount", { count: approved.length }),
    hints.length > 0 && t("draft.hintCount", { count: kinds(hints).length }),
  ]
    .filter(Boolean)
    .join(t("draft.noteSeparator"));
}

export function OtherChecks({ check, onOpen }: { check: Check; onOpen?: (at: Place) => void }) {
  const words = useCheckWords();
  return (
    <div>
      {check.approved.map((one) => (
        <div key={`${one.path}:${one.id}`} className={styles.checkRow}>
          <span>
            <Tag>{t("draft.approvedTag")}</Tag>
            {words(one.item).name}
          </span>
          {onOpen ? <a onClick={() => onOpen(one)}>{placeOf(one)}</a> : <span>{placeOf(one)}</span>}
        </div>
      ))}
      {kinds(check.hints).map((item) => (
        <div key={item} className={styles.checkRow}>
          <span>
            <Tag>{t("skill.notice")}</Tag>
            {words(item).name}
          </span>
          <span>
            {[...new Set(check.hints.filter((one) => one.item === item).map((one) => one.why ?? placeOf(one)))].join(t("common.listSeparator"))}
          </span>
        </div>
      ))}
      {check.passed.map((item) => (
        <div key={item} className={styles.checkRow}>
          <span>
            <Icon name="check" size={14} className={styles.pass} />
            {words(item).name}
          </span>
          <span>{words(item).covers}</span>
        </div>
      ))}
    </div>
  );
}

type Holder = { slug: string; version: number } | { slug: string; draft: string };

interface FilesProps {
  files: SkillFile[];
  of: Holder;
  onOpen?: (at: Place) => void;
}

export const fileOf = (of: Holder, path: string): FileOf => ({ ...of, path });

export function Files({ files, of, onOpen }: FilesProps) {
  const [opened, setOpened] = useState<string>();
  return (
    <>
      {files.map((one) => (
        <button
          key={one.path}
          type="button"
          className={styles.file}
          disabled={one.kind === "binary"}
          onClick={() => (onOpen ? onOpen({ path: one.path }) : setOpened(one.path))}
        >
          <Icon name="file" size={14} />
          <span>{one.path}</span>
          {one.executable && <Tag color="warning">{t("skill.executable")}</Tag>}
          <em>{t("skill.bytes", { count: one.size })}</em>
        </button>
      ))}
      {opened && <FileModal file={fileOf(of, opened)} risks={[]} onClose={() => setOpened(undefined)} />}
    </>
  );
}
