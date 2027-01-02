import type { Step } from "@/components/flow/Flow";
import { t } from "@/i18n";

const PUBLISH: Step = { title: t("common.publish"), hint: t("draft.publishHint") };
const CHECK: Step = { title: t("draft.stepCheck"), hint: t("draft.checkHint") };

export const UPLOAD_STEPS: readonly Step[] = [{ title: t("draft.stepFile"), hint: t("draft.fileHint") }, CHECK, PUBLISH];
export const APPROVAL_STEPS: readonly Step[] = [UPLOAD_STEPS[0]!, CHECK, { title: t("draft.stepApproval") }, PUBLISH];
export const DESCRIPTION_STEPS: readonly Step[] = [{ title: t("draft.stepEdit") }, PUBLISH];
