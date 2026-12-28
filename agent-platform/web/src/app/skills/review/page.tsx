"use client";

import { ErrorBox, NoAccessPage } from "@atlas/ui";
import { Skeleton } from "antd";

import { useSkMe } from "@/api/skill-app";
import { PageFrame } from "@/components/PageFrame";
import { SkillsPage } from "@/features/catalog/SkillsPage";

export default function Page() {
  const { data: me, error, refetch } = useSkMe();
  if (!me)
    return (
      <PageFrame>
        {error ? <ErrorBox error={error} onRetry={() => void refetch()} /> : <Skeleton active />}
      </PageFrame>
    );
  if (!me.can_review) return <NoAccessPage>只有技能管理员能审查技能。</NoAccessPage>;
  return <SkillsPage view="review" />;
}
