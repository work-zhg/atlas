"use client";

import { CardGrid, EmptyState, ErrorBox, errorText, Icon, ItemCard, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { App as AntdApp, Button, Skeleton, Tag } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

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
          <PageHead title="技能市场" sub="平台提供的技能：安装到本企业后，建智能体时就能选用" />
          <ListToolbar>
            <SearchInput value={q} onChange={setQ} placeholder="搜索技能" />
          </ListToolbar>
        </>
      }
    >
      <ErrorBox error={marketQ.error} onRetry={() => void marketQ.refetch()} />
      {marketQ.isPending ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : marketQ.isLoadingError ? null : rows.length === 0 ? (
        <EmptyState>{q ? "没有找到，换个关键词试试" : "市场里还没有技能"}</EmptyState>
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
  const verb = updatable ? "更新" : "安装";

  const confirm = () =>
    modal.confirm({
      title: `${verb} ${skill.slug} v${skill.latest}`,
      content: updatable
        ? "更新后，新建和修改智能体时可以选用新版本。已经在用旧版本的智能体不受影响。"
        : "安装后，本企业的人建智能体时都可以选用它。",
      okText: verb,
      cancelText: "取消",
      onOk: () =>
        install.mutateAsync(skill.slug).then(
          (r) => {
            message.success(`已${verb} ${r.slug} v${r.version}`);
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
      tags={latest?.has_scripts && <Tag>含脚本</Tag>}
      sub={`最新版本 v${skill.latest}`}
      desc={skill.description || "（没有描述）"}
      foot={
        current !== undefined ? (
          <Link href="/skills">在「技能广场」里查看</Link>
        ) : (
          !canInstall && "请联系技能管理员安装"
        )
      }
      actions={
        <>
          {current !== undefined && <Tag color="success">已安装 v{current}</Tag>}
          {canInstall && (current === undefined || updatable) && (
            <Button size="small" type="primary" loading={install.isPending} onClick={confirm}>
              {updatable ? `更新到 v${skill.latest}` : "安装"}
            </Button>
          )}
        </>
      }
    />
  );
}
