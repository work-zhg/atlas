"use client";

import type { ChannelChoiceOut } from "@atlas/api-types/monitoring";
import { Select, Tag } from "antd";
import Link from "next/link";

import { t } from "@/i18n";
import { useChoices } from "@/lib/hooks";

export const fixedOnes = (choices: ChannelChoiceOut[] | undefined) => choices?.filter((c) => c.fixed).map((c) => c.channel_uuid) ?? [];

export function ChannelPick({ value, wrong, keepFixed, onChange }: { value: string[]; wrong: boolean; keepFixed: boolean; onChange: (value: string[]) => void }) {
  const found = useChoices();
  const rows = found.data?.data ?? [];
  const known = new Map(rows.map((c) => [c.channel_uuid, c]));
  const stays = (id: string) => keepFixed && !!known.get(id)?.fixed;
  const gone = found.data ? value.filter((id) => !known.has(id)).map((id) => ({ value: id, label: t("channel.gone") })) : [];
  return (
    <Select<string[]>
      mode="multiple"
      aria-label={t("rule.channels")}
      status={wrong ? "error" : undefined}
      value={found.data ? value : []}
      loading={found.isFetching}
      onChange={(next) => onChange([...value.filter((id) => stays(id) && !next.includes(id)), ...next])}
      optionFilterProp="label"
      placeholder={t("rule.pickChannels")}
      notFoundContent={found.isError ? t("common.loadFailed") : found.isFetching ? t("common.loading") : rows.length ? t("common.nothingFound") : <Link href="/channels">{t("channel.createFirst")}</Link>}
      options={[...rows.map((c) => ({ value: c.channel_uuid, label: c.usable ? c.name : t("channel.unusable", { name: c.name }), disabled: stays(c.channel_uuid) && value.includes(c.channel_uuid) })), ...gone]}
      tagRender={({ value: id, label, closable, onClose }) => (
        <Tag closable={closable && !stays(String(id))} onClose={onClose} style={{ marginInlineEnd: 4 }}>
          {label}
        </Tag>
      )}
    />
  );
}
