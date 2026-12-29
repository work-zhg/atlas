import type { Initiator, OperationKind, StepAction } from "@atlas/api-types/opscenter";

import { t } from "@/i18n";

export const KIND_LABEL: Record<OperationKind, string> = {
  OPEN: t("open.ok"),
  SUSPEND: t("common.disable"),
  RESUME: t("tenant.resume"),
  CLOSE: t("common.close"),
  BACKFILL: t("kind.backfill"),
  SETUP: t("kind.setup"),
};

export const SOURCE_LABEL: Record<Initiator, string> = { OPERATOR: t("kind.opened"), SIGNUP: t("signup.title") };

export const ACTION_LABEL: Record<StepAction, string> = {
  CREATE_TENANT: t("step.createOrg"),
  CONFIRM_TENANT: t("step.confirm"),
  CREATE: t("step.createData"),
  DELETE: t("step.purge"),
  SET_QUOTA: t("step.quota"),
  INSTALL_SKILLS: t("step.skills"),
  BLOCK: t("step.blockSignIn"),
  UNBLOCK: t("step.allowSignIn"),
  SUSPEND: t("step.stop"),
  RESUME: t("step.resume"),
  PURGE: t("step.purge"),
  DELETE_TENANT: t("step.delete"),
};
