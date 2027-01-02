"use client";

import { DataTable, errorText, Icon, ListToolbar, NameCell, NoAccessPage, PageHead, SearchInput } from "@atlas/ui";
import { App as AntdApp, Button, Skeleton, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useSkillCatalog } from "@/api/catalog";
import { useWeakDescriptions } from "@/api/descriptions";
import { useSampleSkill, useSkills, useSkMe } from "@/api/skill-app";
import type { SkillSummary } from "@/api/skill-types";
import { StepCards, Welcome } from "@/components/flow/Flow";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { nameIn } from "./names";
import { SkillDrawer } from "./SkillDrawer";
import styles from "./skills.module.css";
import { type SkillStatus, statusOf } from "./status";
import { UPLOAD_STEPS } from "./steps";

interface Row {
  skill: SkillSummary;
  status: SkillStatus;
  about: string;
  agents: number;
}

export function UploadButton() {
  return (
    <Link href="/skills/upload">
      <Button type="primary" icon={<Icon name="upload" size={14} />}>
        {t("skill.upload")}
      </Button>
    </Link>
  );
}

export function SampleButton() {
  const { message } = AntdApp.useApp();
  const sample = useSampleSkill();
  return (
    <Button loading={sample.isPending} onClick={() => sample.mutate(undefined, { onError: (e) => message.error(errorText(e)) })}>
      {t("draft.downloadSample")}
    </Button>
  );
}

export function MySkillsPage() {
  const router = useRouter();
  const meQ = useSkMe();
  const skillsQ = useSkills();
  const agents = new Map((useSkillCatalog().data?.data ?? []).map((one) => [one.slug, one.references]));
  const weak = new Set(useWeakDescriptions(!!meQ.data?.can_upload).data?.skills);
  const [q, setQ] = useState("");
  const [opened, setOpened] = useState<string>();

  if (meQ.data && !meQ.data.can_upload) return <NoAccessPage>{t("skill.uploadersOnly")}</NoAccessPage>;

  const who = nameIn(skillsQ.data?.people ?? {});
  const mine = (skillsQ.data?.skills ?? []).filter((one) => one.mine || one.draft?.mine);
  const needle = q.trim().toLowerCase();
  const rows: Row[] = mine
    .map((skill) => ({
      skill,
      status: statusOf(skill, who, weak.has(skill.slug)),
      about: skill.latest?.description ?? skill.draft?.description ?? "",
      agents: agents.get(skill.slug) ?? 0,
    }))
    .filter((one) => `${one.skill.slug}\n${one.about}`.toLowerCase().includes(needle))
    .sort((a, b) => b.status.order - a.status.order);
  const first = skillsQ.isSuccess && mine.length === 0;

  const open = ({ skill, status }: Row) => (status.order > 1 && status.href ? router.push(status.href) : setOpened(skill.slug));

  return (
    <PageFrame
      head={
        <>
          <PageHead title={t("nav.myUploads")} extra={!first && meQ.data?.can_upload && <UploadButton />} />
          {!first && (
            <ListToolbar>
              <SearchInput value={q} onChange={setQ} placeholder={t("market.searchSkills")} />
            </ListToolbar>
          )}
        </>
      }
    >
      {meQ.isPending ? (
        <Skeleton active />
      ) : first ? (
        <Welcome title={t("skill.noneUploaded")}>
          <div>{t("draft.whatIsSkill")}</div>
          <StepCards names={UPLOAD_STEPS} />
          <div className={styles.welcomeActions}>
            <SampleButton />
            <UploadButton />
          </div>
        </Welcome>
      ) : (
        <DataTable<Row>
          rowKey={(one) => one.skill.slug}
          dataSource={rows}
          loading={skillsQ.isLoading}
          error={skillsQ.error ?? meQ.error}
          onRetry={() => void skillsQ.refetch()}
          empty={t("agent.noMatch")}
          onOpen={open}
          columns={[
            { title: t("common.skill"), render: (_, one) => <NameCell name={one.skill.slug} sub={<span className={styles.about}>{one.about}</span>} /> },
            {
              title: t("common.status"),
              width: 300,
              render: (_, one) => (
                <>
                  <Tag color={one.status.tag.color}>{one.status.tag.label}</Tag>
                  {one.skill.latest && <span className={styles.version}>v{one.skill.latest.version}</span>}
                  {one.status.text && (
                    <div className={styles.now} data-tone={one.status.tone}>
                      {one.status.text}
                    </div>
                  )}
                </>
              ),
            },
            {
              title: t("studio.inUse"),
              width: 130,
              render: (_, one) => (one.skill.latest ? t("skill.agentCount", { count: one.agents }) : "—"),
            },
            {
              title: "",
              width: 120,
              align: "right",
              render: (_, one) => (
                <Button
                  size="small"
                  type={one.status.order > 1 ? "primary" : "default"}
                  ghost={one.status.order > 1}
                  onClick={() => (one.status.href ? router.push(one.status.href) : setOpened(one.skill.slug))}
                >
                  {one.status.action}
                </Button>
              ),
            },
          ]}
        />
      )}
      <SkillDrawer slug={opened} onClose={() => setOpened(undefined)} />
    </PageFrame>
  );
}
