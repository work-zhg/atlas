"use client";

import { t } from "@/i18n";

import { useChoices } from "./hooks";

export function useChannelNames() {
  const { data } = useChoices();
  const names = new Map(data?.data.map((c) => [c.channel_uuid, c.name]));
  return (ids: string[]) => ids.map((id) => names.get(id) ?? t("channel.gone")).join(t("common.listSeparator"));
}
