"use client";

import { Icon } from "@atlas/ui";

import type { Description } from "@/api/descriptions";
import type { Draft } from "@/api/skill-types";
import { Block, Spinner } from "@/components/flow/Flow";
import { progressText } from "@/features/descriptions/progress";
import { t } from "@/i18n";
import styles from "./skills.module.css";

export function DraftChecking({ draft, test }: { draft: Draft; test: Description | undefined }) {
  const tested = !!test && !test.progress && test.state !== "untested";
  return (
    <Block>
      <b>{t("draft.checking")}</b>
      <ul className={styles.progress}>
        <Line done={draft.to_check > 0 && draft.checked >= draft.to_check} count={t("draft.ratio", { done: draft.checked, total: draft.to_check })}>
          {t("skill.safetyCheck")}
        </Line>
        <Line done={tested}>{test?.progress ? progressText(test.progress) : tested ? t("description.tested") : t("description.testing")}</Line>
      </ul>
      <div className={styles.muted}>{t("draft.canLeave")}</div>
    </Block>
  );
}

function Line({ done, count, children }: { done: boolean; count?: string; children: string }) {
  return (
    <li data-done={done || undefined}>
      {done ? <Icon name="check" size={14} /> : <Spinner />}
      <span>{children}</span>
      {count && <em>{count}</em>}
    </li>
  );
}
