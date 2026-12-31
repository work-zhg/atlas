import { useViews } from "@atlas/views-ui";

import { t } from "@/i18n";

import { ENDPOINT } from "./api";
import { useMe } from "./hooks";

export function useRoom(used: number | undefined): { full?: string; denied?: string } {
  const { data: me } = useMe();
  const { data: views } = useViews(ENDPOINT);
  const none = views && !views.data.some((v) => v.readable);
  return {
    full: me && used !== undefined && used >= me.max_rules ? t("rule.full", { count: me.max_rules }) : undefined,
    denied: none && !me?.platform ? noViews(views.data.find((v) => v.owners.length)?.owners) : undefined,
  };
}

const noViews = (owners: string[] | undefined) => (owners ? t("view.askOwners", { owners: owners.join(t("common.listSeparator")) }) : t("view.askAdmin"));
