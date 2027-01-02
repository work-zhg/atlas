"use client";

import { date, ErrorBox, RowActions } from "@atlas/ui";
import { Alert, App as AntdApp, Button, Drawer, Select, Skeleton, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { useSkill, type SkillAction, useSkillAction, useSkills, useSkMe } from "@/api/skill-app";
import type { Skill, SkillSummary } from "@/api/skill-types";
import { Fold, Heading, Notice } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { useAskReason } from "./AskReason";
import { Files, OtherChecks, otherNote } from "./CheckPanels";
import { nameIn } from "./names";
import styles from "./skills.module.css";
import { releasedTag, statusOf } from "./status";

export function SkillDrawer({ slug, onClose }: { slug: string | undefined; onClose: () => void }) {
  return (
    <Drawer open={!!slug} width={560} title={null} onClose={onClose} destroyOnClose>
      {slug && <Opened key={slug} slug={slug} />}
    </Drawer>
  );
}

function Opened({ slug }: { slug: string }) {
  const skillQ = useSkill(slug);
  const summary = useSkills().data?.skills.find((one) => one.slug === slug);
  if (skillQ.data) return <Detail skill={skillQ.data} summary={summary} />;
  if (skillQ.error) return <ErrorBox error={skillQ.error} onRetry={() => void skillQ.refetch()} />;
  return <Skeleton active paragraph={{ rows: 8 }} />;
}

function Detail({ skill, summary }: { skill: Skill; summary: SkillSummary | undefined }) {
  const { message } = AntdApp.useApp();
  const ask = useAskReason();
  const act = useSkillAction();
  const canReview = !!useSkMe().data?.can_review;
  const versions = [...skill.versions].sort((a, b) => b.version - a.version);
  const [picked, setPicked] = useState<number>();
  const version = versions.find((one) => one.version === picked) ?? versions[0];
  if (!version) return null;

  const who = nameIn(skill.people);
  const newest = version === versions[0];
  const draft = summary?.draft?.mine ? statusOf(summary, who, false) : undefined;
  const editable = newest && !!summary?.editable && !summary.draft;
  const tag = releasedTag(version.status);

  const change = (action: SkillAction, title: string, required = false) =>
    ask({
      title,
      label: t("common.reason"),
      required,
      onSubmit: async (reason) => {
        await act.mutateAsync({ slug: skill.slug, version: version.version, action, reason: reason || undefined });
        message.success(t("skill.actionDone", { label: title }));
      },
    });

  return (
    <>
      <div className={styles.detailHead}>
        <div>
          <h2>
            {skill.slug}
            <Tag color={tag.color}>{tag.label}</Tag>
          </h2>
          <div className={styles.muted}>
            {skill.source === "tenant"
              ? t("skill.uploadedByOn", { name: who(version.uploaded_by), date: date(version.published_at ?? version.created_at) })
              : t("skill.fromMarket")}
          </div>
        </div>
        {versions.length > 1 ? (
          <Select
            size="small"
            value={version.version}
            onChange={setPicked}
            options={versions.map((one) => ({ value: one.version, label: `v${one.version} · ${releasedTag(one.status).label}` }))}
          />
        ) : (
          <span className={styles.version}>v{version.version}</span>
        )}
        {editable && (
          <Link href={`/skills/upload/${skill.slug}`}>
            <Button>{t("market.update")}</Button>
          </Link>
        )}
        {canReview && version.status !== "revoked" && (
          <RowActions
            items={[
              version.status === "published" && { key: "disable", label: t("common.disable"), onClick: () => change("disable", t("skill.disableNote")) },
              version.status === "disabled" && { key: "enable", label: t("common.enable"), onClick: () => change("enable", t("skill.enableAgain")) },
              { key: "revoke", label: t("skill.emergencyTakedown"), danger: true, onClick: () => change("revoke", t("skill.emergencyTakedownReason"), true) },
            ]}
          />
        )}
      </div>

      {draft?.href && (
        <div style={{ marginTop: 14 }}>
          <Notice
            tone="warn"
            title={t("draft.unpublished")}
            action={
              <Link href={draft.href}>
                <Button size="small">{draft.action}</Button>
              </Link>
            }
          >
            {draft.text}
          </Notice>
        </div>
      )}
      {version.status === "revoked" && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 14 }}
          message={t("skill.takenDown")}
          description={t("skill.takenDownNote", { reason: version.status_reason ?? "" })}
        />
      )}

      <Heading>{t("common.description")}</Heading>
      <div className={styles.text}>{version.description}</div>
      {editable && (
        <div className={styles.under}>
          <Link href={`/skills/improve/${skill.slug}`}>
            <Button size="small">{t("description.improve")}</Button>
          </Link>
        </div>
      )}

      <div style={{ height: 16 }} />
      <Fold title={t("common.files")} note={t("skill.fileCount", { count: version.file_count })}>
        <Files files={version.files} of={{ slug: skill.slug, version: version.version }} />
      </Fold>
      <Fold title={t("skill.safetyCheck")} note={otherNote(version.check)}>
        <OtherChecks check={version.check} />
      </Fold>
    </>
  );
}

