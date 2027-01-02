"use client";

import { dateTime, errorText } from "@atlas/ui";
import { App as AntdApp, Button } from "antd";
import Link from "next/link";

import { useSkillCatalog } from "@/api/catalog";
import { useDraftActions } from "@/api/skill-app";
import type { Draft, SkillVersion } from "@/api/skill-types";
import { Block, Facts, Flow, Milestone, Said } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { askHref } from "@/lib/chat-draft";
import styles from "./skills.module.css";
import { APPROVAL_STEPS } from "./steps";
import { useCheckWords } from "./useCheckWords";

const MINE = "/skills/mine";

export function useLeftRisks(draft: Draft): string {
  const words = useCheckWords();
  const { risks, unfinished } = draft.check;
  const said = [
    ...risks.map((one) => words(one.item).title ?? words(one.item).name),
    ...unfinished.map((one) => t("draft.notCheckedShort", { name: words(one.item).name })),
  ];
  return [...new Set(said)].join(t("common.listSeparator"));
}

export function WaitingApproval({ draft }: { draft: Draft }) {
  const { message } = AntdApp.useApp();
  const { withdraw } = useDraftActions(draft.slug);
  const left = useLeftRisks(draft);
  return (
    <Flow
      title={draft.slug}
      back={MINE}
      steps={{ names: APPROVAL_STEPS, current: 2 }}
      foot={
        <>
          <span>{t("draft.lockedInReview")}</span>
          <Button loading={withdraw.isPending} onClick={() => withdraw.mutate(undefined, { onError: (e) => message.error(errorText(e)) })}>
            {t("draft.withdraw")}
          </Button>
        </>
      }
    >
      <Milestone icon="clock" tone="warn" title={t("draft.waiting")}>
        <p className={styles.muted}>{t("draft.waitingHint")}</p>
        {draft.in_use !== null && <p className={styles.muted}>{t("draft.stillInUse", { version: draft.in_use })}</p>}
      </Milestone>
      <Block>
        <Facts
          items={[
            { label: t("draft.submittedAt"), value: dateTime(draft.submitted_at ?? "") },
            { label: t("draft.leftRisks"), value: left },
            { label: t("draft.approvalReason"), value: draft.reason },
          ]}
        />
      </Block>
    </Flow>
  );
}

export function Published({ version, question }: { version: SkillVersion; question?: string }) {
  const { slug } = version;
  const agents = useSkillCatalog().data?.data.find((one) => one.slug === slug)?.references ?? 0;
  const first = version.version === 1;
  return (
    <Milestone icon="check" tone="good" title={t("draft.published", { name: slug, version: version.version })}>
      <p className={styles.muted}>{first ? t("draft.usableNow") : t("draft.nowNextTurn")}</p>
      {!first && agents > 0 && <p className={styles.muted}>{t("draft.pinnedAgents", { count: agents })}</p>}
      {question && <Said label={t("draft.tryAsking")}>{question}</Said>}
      <div className={styles.welcomeActions}>
        <Link href={MINE}>
          <Button>{t("draft.backToMine")}</Button>
        </Link>
        <Link href={askHref(question)}>
          <Button type="primary">{t("draft.tryInChat")}</Button>
        </Link>
      </div>
    </Milestone>
  );
}
