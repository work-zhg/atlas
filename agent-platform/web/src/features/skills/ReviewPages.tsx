"use client";

import { DataTable, dateTime, ErrorBox, errorText, NameCell, NoAccessPage, PageHead } from "@atlas/ui";
import { App as AntdApp, Button, Skeleton } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useSkillCatalog } from "@/api/catalog";
import { useDraft, useDraftActions, useSkills, useSkMe } from "@/api/skill-app";
import type { Draft, SkillSummary } from "@/api/skill-types";
import { Block, Facts, Flow, Fold, Heading } from "@/components/flow/Flow";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { useAskReason } from "./AskReason";
import { Files, OtherChecks, otherNote, type Place, RiskCard } from "./CheckPanels";
import { FileModal } from "./FileModal";
import { nameIn } from "./names";
import styles from "./skills.module.css";
import { useCheckWords } from "./useCheckWords";

const REVIEW = "/skills/review";

export function ReviewList() {
  const router = useRouter();
  const meQ = useSkMe();
  const skillsQ = useSkills();
  const words = useCheckWords();
  if (meQ.data && !meQ.data.can_review) return <NoAccessPage>{t("skill.reviewersOnly")}</NoAccessPage>;
  const who = nameIn(skillsQ.data?.people ?? {});
  const waiting = (skillsQ.data?.skills ?? []).filter((one) => one.draft?.stage === "in_review");
  const open = (one: SkillSummary) => router.push(`/skills/review/${one.slug}`);
  return (
    <PageFrame head={<PageHead title={t("nav.toReview")} />}>
      <DataTable<SkillSummary>
        rowKey="slug"
        dataSource={waiting}
        loading={skillsQ.isLoading || meQ.isLoading}
        error={skillsQ.error ?? meQ.error}
        onRetry={() => void skillsQ.refetch()}
        empty={t("skill.noneToReview")}
        onOpen={open}
        columns={[
          { title: t("common.skill"), render: (_, one) => <NameCell name={one.slug} sub={<span className={styles.about}>{one.draft?.description}</span>} /> },
          {
            title: t("draft.risks"),
            width: 240,
            render: (_, one) =>
              [...new Set([...(one.draft?.risks ?? []), ...(one.draft?.unfinished ?? [])])].map((id) => words(id).name).join(t("common.listSeparator")),
          },
          { title: t("draft.approvalReason"), width: 260, render: (_, one) => one.draft?.reason },
          {
            title: t("draft.applicant"),
            width: 160,
            render: (_, one) => <NameCell name={who(one.draft?.by ?? "")} sub={dateTime(one.draft?.submitted_at ?? "")} />,
          },
          {
            title: "",
            width: 90,
            align: "right",
            render: (_, one) => (
              <Button size="small" type="primary" ghost onClick={() => open(one)}>
                {t("draft.review")}
              </Button>
            ),
          },
        ]}
      />
    </PageFrame>
  );
}

export function ReviewPage({ slug }: { slug: string }) {
  const meQ = useSkMe();
  const draftQ = useDraft(slug, !!meQ.data?.can_review);
  if (meQ.data && !meQ.data.can_review) return <NoAccessPage>{t("skill.reviewersOnly")}</NoAccessPage>;
  if (!draftQ.data)
    return (
      <Flow title={slug} back={REVIEW}>
        {draftQ.error ? <ErrorBox error={draftQ.error} onRetry={() => void draftQ.refetch()} /> : <Skeleton active />}
      </Flow>
    );
  return <Reviewing draft={draftQ.data} />;
}

function Reviewing({ draft }: { draft: Draft }) {
  const { slug, check } = draft;
  const router = useRouter();
  const { message } = AntdApp.useApp();
  const ask = useAskReason();
  const words = useCheckWords();
  const { approve, reject } = useDraftActions(slug);
  const agents = useSkillCatalog().data?.data.find((one) => one.slug === slug)?.references ?? 0;
  const [opened, setOpened] = useState<Place>();
  const by = nameIn(draft.people)(draft.uploaded_by);
  const waiting = draft.stage === "in_review";

  const leave = (said: string) => {
    message.success(said);
    router.push(REVIEW);
  };
  const refuse = () =>
    ask({
      title: t("draft.reject"),
      label: t("draft.whatToFix"),
      placeholder: t("draft.whatToFixHint"),
      required: true,
      onSubmit: async (reason) => {
        await reject.mutateAsync(reason);
        leave(t("draft.rejectedDone", { name: by }));
      },
    });

  return (
    <Flow
      title={t("draft.reviewOf", { slug })}
      back={REVIEW}
      foot={
        waiting && (
          <>
            <span>{t("draft.afterApproval", { name: by })}</span>
            <Button onClick={refuse}>{t("draft.reject")}</Button>
            <Button
              type="primary"
              loading={approve.isPending}
              onClick={() =>
                approve.mutate(undefined, {
                  onSuccess: () => leave(t("draft.approvedDone", { name: by })),
                  onError: (e) => message.error(errorText(e)),
                })
              }
            >
              {t("skill.approve")}
            </Button>
          </>
        )
      }
    >
      <Block>
        <Facts
          items={[
            { label: t("draft.applicant"), value: t("draft.byAt", { name: by, time: dateTime(draft.submitted_at ?? "") }) },
            {
              label: t("draft.publishing"),
              value:
                draft.in_use !== null
                  ? t("draft.updating", { count: agents, version: draft.in_use })
                  : t("draft.firstRelease"),
            },
            { label: t("draft.approvalReason"), value: draft.reason },
          ]}
        />
      </Block>
      <Heading>{t("draft.leftRisks")}</Heading>
      {check.risks.map((one, i) => (
        <RiskCard key={`${one.path}:${one.id}`} risk={one} number={i + 1} onOpen={setOpened} />
      ))}
      {check.unfinished.map((one) => (
        <div key={`${one.path}:${one.item}`} className={styles.fixed}>
          <b>{t("draft.notChecked", { name: words(one.item).name, path: one.path })}</b>
          <span>{one.too_large ? t("draft.tooLarge", { path: one.path }) : one.reason}</span>
        </div>
      ))}
      <Heading>{t("common.description")}</Heading>
      <Block>{draft.description}</Block>
      <Fold title={t("draft.otherChecks")} note={otherNote(check)}>
        <OtherChecks check={check} onOpen={setOpened} />
      </Fold>
      <Fold title={t("common.files")} note={t("skill.fileCount", { count: draft.files.length })}>
        <Files files={draft.files} of={{ slug, draft: draft.updated_at }} onOpen={setOpened} />
      </Fold>
      {opened && (
        <FileModal
          file={{ slug, path: opened.path, draft: draft.updated_at }}
          line={opened.line}
          risks={check.risks.filter((one) => one.path === opened.path && one.line > 0)}
          onClose={() => setOpened(undefined)}
        />
      )}
    </Flow>
  );
}
