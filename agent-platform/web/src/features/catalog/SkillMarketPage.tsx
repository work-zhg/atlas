"use client";

import { CardGrid, EmptyState, ErrorBox, errorText, Icon, ItemCard, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { App as AntdApp, Button, Skeleton, Tag } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { useInstallSkill, useSkillMarket, useSkMe } from "@/api/skill-app";
import type { MarketSkill } from "@/api/skill-types";
import { PageFrame } from "@/components/PageFrame";
import pageStyles from "@/features/agents/agents.module.css";

export function SkillMarketPage() {
  const marketQ = useSkillMarket();
  const canInstall = !!useSkMe().data?.can_review;
  const [q, setQ] = useState("");

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (marketQ.data ?? []).filter(
      (s) => !needle || s.slug.toLowerCase().includes(needle) || (s.description ?? "").toLowerCase().includes(needle),
    );
  }, [marketQ.data, q]);

  return (
    <PageFrame
      head={
        <>
          <PageHead title={t("nav.skillMarket")} sub={t("market.skillIntro")} />
          <ListToolbar>
            <SearchInput value={q} onChange={setQ} placeholder={t("market.searchSkills")} />
          </ListToolbar>
        </>
      }
    >
      <ErrorBox error={marketQ.error} onRetry={() => void marketQ.refetch()} />
      {marketQ.isPending ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : marketQ.isLoadingError ? null : rows.length === 0 ? (
        <EmptyState>{q ? t("agent.noMatch") : t("market.noSkills")}</EmptyState>
      ) : (
        <CardGrid>
          {rows.map((s) => (
            <MarketCard key={s.slug} skill={s} canInstall={canInstall} />
          ))}
        </CardGrid>
      )}
    </PageFrame>
  );
}

function MarketCard({ skill, canInstall }: { skill: MarketSkill; canInstall: boolean }) {
  const { message, modal } = AntdApp.useApp();
  const install = useInstallSkill();
  const latest = skill.versions.find((v) => v.version === skill.latest);
  const current = skill.installed.at(-1);
  const updatable = current !== undefined && skill.latest != null && current < skill.latest;
  const verb = updatable ? t("market.update") : t("market.install");

  const confirm = () =>
    modal.confirm({
      title: `${verb} ${skill.slug} v${skill.latest}`,
      content: updatable
        ? t("market.updateNote")
        : t("market.installNote"),
      okText: verb,
      cancelText: t("common.cancel"),
      onOk: () =>
        install.mutateAsync(skill.slug).then(
          (r) => {
            message.success(updatable ? t("market.updated", { slug: r.slug, version: r.version }) : t("market.installed", { slug: r.slug, version: r.version }));
          },
          (e: Error) => {
            message.error(errorText(e));
          },
        ),
    });

  return (
    <ItemCard
      icon={
        <span className={pageStyles.avatar} style={{ background: "#fef3c7", color: "#b45309" }}>
          <Icon name="spark" size={18} />
        </span>
      }
      title={skill.slug}
      tags={latest?.has_scripts && <Tag>{t("skill.hasScripts")}</Tag>}
      sub={t("market.latestVersion", { version: skill.latest })}
      desc={skill.description || t("common.noDescription")}
      foot={
        current !== undefined ? (
          <Link href="/skills">{t("market.viewInSkills")}</Link>
        ) : (
          !canInstall && t("market.askAdmin")
        )
      }
      actions={
        <>
          {current !== undefined && <Tag color="success">{t("market.installedVersion", { version: current })}</Tag>}
          {canInstall && (current === undefined || updatable) && (
            <Button size="small" type="primary" loading={install.isPending} onClick={confirm}>
              {updatable ? t("market.updateTo", { version: skill.latest }) : t("market.install")}
            </Button>
          )}
        </>
      }
    />
  );
}
