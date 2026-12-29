import type { AppCreate } from "@atlas/api-types/usercenter";

import { t } from "@/i18n";
import { english } from "@/lib/names";

import type { Field } from "./FieldsDrawer";

export const appFields = (platform = false): Field<AppCreate>[] => [
  { name: "name", label: t("field.name"), required: true },
  { name: english("name"), label: t("field.nameEnglish"), placeholder: t("field.englishHint") },
  {
    name: "code",
    label: t("app.code"),
    placeholder: t("app.codeExample"),
    disabled: platform,
    tooltip: platform ? t("app.platformCode") : undefined,
    pattern: { value: /^[a-z][a-z0-9-]{1,31}$/, message: t("app.codeRule") },
  },
  { name: "home_url", label: t("app.homeUrl"), placeholder: "https://", tooltip: t("app.homeUrlHint") },
  { name: "icon", label: t("menu.icon"), placeholder: t("menu.iconHint") },
  { name: "description", label: t("field.description"), textarea: true },
  { name: english("description"), label: t("field.descriptionEnglish"), textarea: true },
];
