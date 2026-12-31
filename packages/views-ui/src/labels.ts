import type { DataView, ViewColumn } from "./api";
import { t } from "./i18n";

export const KIND: Record<DataView["kind"], string> = { platform: t("view.ofPlatform"), tenant: t("view.ofTenant") };

export const TYPE: Record<ViewColumn["type"], string> = {
  text: t("field.text"),
  number: t("field.number"),
  date: t("field.date"),
  time: t("common.time"),
};
