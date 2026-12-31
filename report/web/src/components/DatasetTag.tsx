import { Icon } from "@atlas/ui";
import { Tag } from "antd";

import { t } from "@/i18n";
import type { DatasetBrief, Origin } from "@/lib/types";

export const ORIGIN: Record<Origin, string> = { view: t("origin.view"), own: t("origin.own"), metrics: t("origin.metrics") };

export function sourceText({ origin, source_names }: Pick<DatasetBrief, "origin" | "source_names">): string {
  if (origin === "metrics") return ORIGIN.metrics;
  if (source_names.length) return source_names.join(t("common.listSeparator"));
  return origin === "own" ? t("problem.sourceDeleted") : ORIGIN.view;
}

export function VisibilityTag({ visibility, readable }: Pick<DatasetBrief, "visibility" | "readable">) {
  if (visibility === "public") return <Tag color="success">{t("dataset.public")}</Tag>;
  return (
    <Tag icon={readable ? undefined : <Icon name="lock" size={11} style={{ marginRight: 3 }} />} title={readable ? undefined : t("dataset.noAccess")}>
      {t("dataset.private")}
    </Tag>
  );
}
