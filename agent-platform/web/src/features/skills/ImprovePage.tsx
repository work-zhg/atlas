"use client";

import { errorText, NotFoundPage } from "@atlas/ui";
import { App as AntdApp, Button } from "antd";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useRetest, useSkillDescription } from "@/api/descriptions";
import { useDescribeSkill, useSkills } from "@/api/skill-app";
import { Block, Flow, Heading, Waiting } from "@/components/flow/Flow";
import { DescriptionBox } from "@/features/descriptions/DescriptionBox";
import { t } from "@/i18n";
import styles from "./skills.module.css";
import { DESCRIPTION_STEPS } from "./steps";

export function ImprovePage({ slug }: { slug: string }) {
  const router = useRouter();
  const { message } = AntdApp.useApp();
  const skillsQ = useSkills();
  const skill = skillsQ.data?.skills.find((one) => one.slug === slug);
  const editable = !!skill?.editable && !skill.draft;
  const testQ = useSkillDescription(slug, editable);
  const retest = useRetest();
  const describe = useDescribeSkill(slug);
  const title = t("description.improveOf", { name: slug });
  const drafted = !!skill?.draft;

  useEffect(() => {
    if (drafted) router.replace(`/skills/upload/${slug}`);
  }, [drafted, router, slug]);

  if (!skillsQ.data || drafted) return <Waiting title={title} back="/skills/mine" error={skillsQ.error} onRetry={() => void skillsQ.refetch()} />;
  if (!skill?.latest || !editable) return <NotFoundPage />;
  return (
    <Flow
      title={title}
      back="/skills/mine"
      steps={{ names: DESCRIPTION_STEPS, current: 0 }}
      foot={
        <>
          <span>{t("description.changeFirst")}</span>
          <Button type="primary" disabled>
            {t("common.publish")}
          </Button>
        </>
      }
    >
      <Heading>{t("common.description")}</Heading>
      <Block>
        <p className={styles.intro}>{t("description.whyItMatters")}</p>
        <DescriptionBox
          result={testQ.data}
          error={testQ.error}
          text={skill.latest.description}
          adopted={t("draft.adopted")}
          onSave={(text) => describe.mutateAsync(text)}
          onRetry={() =>
            testQ.error ? void testQ.refetch() : retest.skill.mutate(slug, { onError: (e) => message.error(errorText(e)) })
          }
        />
      </Block>
    </Flow>
  );
}
