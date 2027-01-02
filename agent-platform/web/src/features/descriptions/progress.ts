import type { Description } from "@/api/descriptions";
import { t } from "@/i18n";

const STEP = {
  questions: () => t("description.writingQuestions"),
  testing: (done: number, total: number) => t("description.testingCount", { done, total }),
  suggesting: (done: number, total: number) =>
    done > 0 ? t("description.testingSuggestion", { done, total }) : t("description.writing"),
};

export const progressText = ({ step, done, total }: NonNullable<Description["progress"]>) => STEP[step](done, total);
