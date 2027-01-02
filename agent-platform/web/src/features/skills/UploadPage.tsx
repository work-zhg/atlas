"use client";

import { NoAccessPage, NotFoundPage } from "@atlas/ui";
import { Button } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useSkillCatalog } from "@/api/catalog";
import { useDraft, useSkills, useSkMe } from "@/api/skill-app";
import type { SkillSummary, SkillVersion } from "@/api/skill-types";
import { Flow, type Step, Waiting, Welcome } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { DraftEditor } from "./DraftEditor";
import { nameIn } from "./names";
import { PackageDrop } from "./PackageDrop";
import { Published, WaitingApproval } from "./Outcomes";
import styles from "./skills.module.css";
import { APPROVAL_STEPS, DESCRIPTION_STEPS, UPLOAD_STEPS } from "./steps";
import { useDropDraft } from "./useDropDraft";

const MINE = "/skills/mine";

export function NewSkillPage() {
  const router = useRouter();
  const meQ = useSkMe();
  if (!meQ.data) return <Waiting title={t("skill.upload")} back={MINE} error={meQ.error} onRetry={() => void meQ.refetch()} />;
  if (!meQ.data.can_upload) return <NoAccessPage>{t("skill.uploadersOnly")}</NoAccessPage>;
  return (
    <Flow title={t("skill.upload")} back={MINE} steps={{ names: UPLOAD_STEPS, current: 0, hints: true }}>
      <PackageDrop onDone={(draft) => router.replace(`/skills/upload/${draft.slug}`)} />
    </Flow>
  );
}

interface Done {
  version: SkillVersion;
  steps: readonly Step[];
  question?: string;
}

export function SkillUploadPage({ slug }: { slug: string }) {
  const skillsQ = useSkills();
  const meQ = useSkMe();
  const skill = skillsQ.data?.skills.find((one) => one.slug === slug);
  const [done, setDone] = useState<Done>();
  const [again, setAgain] = useState(false);
  const drop = useDropDraft(slug, !!skill?.latest);
  const draftQ = useDraft(slug, !!skill?.draft?.mine && !done && !drop.isGone);

  if (done)
    return (
      <Flow title={slug} back={MINE} steps={{ names: done.steps, current: done.steps.length }}>
        <Published version={done.version} question={done.question} />
      </Flow>
    );
  if (drop.isGone) return <Waiting title={slug} back={MINE} />;
  const error = skillsQ.error ?? meQ.error ?? draftQ.error;
  if (!skillsQ.data || !meQ.data || (skill?.draft?.mine && !draftQ.data))
    return (
      <Waiting
        title={slug}
        back={MINE}
        error={error}
        onRetry={() => {
          void skillsQ.refetch();
          void meQ.refetch();
          void draftQ.refetch();
        }}
      />
    );
  if (!meQ.data.can_upload) return <NoAccessPage>{t("skill.uploadersOnly")}</NoAccessPage>;
  if (!skill) return skillsQ.isFetching ? <Waiting title={slug} back={MINE} /> : <NotFoundPage />;
  if (skill.draft && !skill.draft.mine) {
    return <Taken slug={slug} by={nameIn(skillsQ.data.people)(skill.draft.by)} onDrop={meQ.data.can_review ? drop.ask : undefined} />;
  }

  const draft = draftQ.data;
  if (!draft || again) {
    return (
      <Flow title={draft || !skill.latest ? slug : t("draft.updateTitle", { slug })} back={MINE} steps={{ names: UPLOAD_STEPS, current: 0 }}>
        <PackageDrop slug={slug} onDone={() => setAgain(false)} />
        <UpdateNote skill={skill} replacing={!!draft} />
        {again && <Button onClick={() => setAgain(false)}>{t("common.cancel")}</Button>}
      </Flow>
    );
  }
  if (draft.stage === "in_review") return <WaitingApproval draft={draft} />;
  const steps = draft.origin === "description" ? DESCRIPTION_STEPS : draft.reviewed_by && !draft.review_note ? APPROVAL_STEPS : UPLOAD_STEPS;
  return (
    <DraftEditor
      draft={draft}
      steps={steps}
      onReupload={() => setAgain(true)}
      onDrop={drop.ask}
      onPublished={(version, question) => setDone({ version, steps, question })}
    />
  );
}

function UpdateNote({ skill, replacing }: { skill: SkillSummary; replacing: boolean }) {
  const agents = useSkillCatalog().data?.data.find((one) => one.slug === skill.slug)?.references;
  if (replacing) return <p className={styles.muted}>{t("draft.replaceNote")}</p>;
  if (!skill.latest || agents === undefined) return null;
  return <p className={styles.muted}>{t("draft.stillUsing", { count: agents, version: skill.latest.version })}</p>;
}

function Taken({ slug, by, onDrop }: { slug: string; by: string; onDrop?: () => void }) {
  return (
    <Flow title={slug} back={MINE}>
      <Welcome title={t("draft.takenBy", { name: by })}>
        <div>{t("draft.takenHint")}</div>
        {onDrop && (
          <div className={styles.welcomeActions}>
            <Button onClick={onDrop}>{t("draft.delete")}</Button>
          </div>
        )}
      </Welcome>
    </Flow>
  );
}
