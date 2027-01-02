"use client";

import { CardGrid, EmptyState, ErrorBox, Icon, ItemCard, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { Skeleton, Tag } from "antd";
import { useState } from "react";

import { useSkillCatalog } from "@/api/catalog";
import { useSkills, useSkMe } from "@/api/skill-app";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { UploadButton } from "./MySkillsPage";
import { nameIn } from "./names";
import { SkillDrawer } from "./SkillDrawer";
import styles from "./skills.module.css";

export function SkillPlazaPage() {
  const skillsQ = useSkills();
  const canUpload = !!useSkMe().data?.can_upload;
  const agents = new Map((useSkillCatalog().data?.data ?? []).map((one) => [one.slug, one.references]));
  const [q, setQ] = useState("");
  const [opened, setOpened] = useState<string>();

  const who = nameIn(skillsQ.data?.people ?? {});
  const needle = q.trim().toLowerCase();
  const used = (slug: string) => agents.get(slug) ?? 0;
  const shown = (skillsQ.data?.skills ?? [])
    .filter((one) => one.latest?.status === "published")
    .filter((one) => `${one.slug}\n${one.latest?.description}`.toLowerCase().includes(needle))
    .sort((a, b) => used(b.slug) - used(a.slug));

  return (
    <PageFrame
      head={
        <>
          <PageHead title={t("nav.skillPlaza")} extra={canUpload && <UploadButton />} />
          <ListToolbar>
            <SearchInput value={q} onChange={setQ} placeholder={t("market.searchSkills")} />
          </ListToolbar>
        </>
      }
    >
      <ErrorBox error={skillsQ.error} onRetry={() => void skillsQ.refetch()} />
      {skillsQ.isPending && <Skeleton active paragraph={{ rows: 6 }} />}
      {skillsQ.data && shown.length === 0 && <EmptyState>{q ? t("agent.noMatch") : t("skill.nonePublished")}</EmptyState>}
      <CardGrid>
        {shown.map((one) => (
          <ItemCard
            key={one.slug}
            onOpen={() => setOpened(one.slug)}
            icon={
              <span className={styles.icon}>
                <Icon name="spark" size={18} />
              </span>
            }
            title={one.slug}
            tags={one.latest?.has_scripts && <Tag>{t("skill.hasScripts")}</Tag>}
            sub={one.source === "tenant" ? t("skill.uploadedBy", { name: who(one.created_by) }) : t("nav.skillMarket")}
            desc={one.latest?.description || t("common.noDescription")}
            foot={
              <>
                <Icon name="bot" size={13} />
                {t("skill.usedByAgents", { count: used(one.slug) })}
              </>
            }
          />
        ))}
      </CardGrid>
      <SkillDrawer slug={opened} onClose={() => setOpened(undefined)} />
    </PageFrame>
  );
}
