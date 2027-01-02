import { t } from "@/i18n";

const ACCOUNT = /^[0-9a-f]{8}-[0-9a-f-]{27}$/i;

export const nameIn = (people: Record<string, string>) => (id: string) =>
  people[id] ?? (ACCOUNT.test(id) ? t("skill.formerEmployee") : id);
