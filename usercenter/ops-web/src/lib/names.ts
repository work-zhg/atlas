import type { components } from "@atlas/api-types/usercenter";
import { SOURCE_LOCALE } from "@atlas/web-core";

type Names = components["schemas"]["Names"];

const ENGLISH = "en-US";

export const english = (field: string): ["translations", string, string] => ["translations", ENGLISH, field];

export const editable = <Row extends { translations: Names }>(row: Row): Row => ({
  ...row,
  ...row.translations[SOURCE_LOCALE],
});
