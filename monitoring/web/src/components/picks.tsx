"use client";

import type { Picked } from "@atlas/api-types/monitoring";
import { useDebounced } from "@atlas/ui";
import { Select } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
import { useChoices, useMe, useOptions } from "@/lib/hooks";

interface Option {
  value: string;
  label: string;
}

const waiting = (found: { isError: boolean; isFetching: boolean }) => (found.isError ? t("common.loadFailed") : found.isFetching ? t("common.loading") : null);

export function ObjectPick({ metric, dimension, value, onChange }: { metric: string; dimension: string; value: Picked[]; onChange: (value: Picked[]) => void }) {
  const [typed, setTyped] = useState("");
  const found = useOptions(metric, dimension, useDebounced(typed.trim(), 300));
  return (
    <Select<Option[]>
      mode="multiple"
      labelInValue
      filterOption={false}
      searchValue={typed}
      onSearch={setTyped}
      value={value.map((p) => ({ value: p.key, label: p.name || p.key }))}
      onChange={(held) => onChange(held.map((o) => ({ key: o.value, name: o.label })))}
      placeholder={t("rule.pickObjects")}
      notFoundContent={waiting(found) ?? t("common.nothingFound")}
      options={found.data?.data.map((o) => ({ value: o.key, label: o.name }))}
    />
  );
}

export function ChannelPick({ value, wrong, onChange }: { value: string[]; wrong: boolean; onChange: (value: string[]) => void }) {
  const { data: me } = useMe();
  const found = useChoices();
  const rows = found.data?.data ?? [];
  const known = new Set(rows.map((c) => c.channel_uuid));
  const gone = found.data ? value.filter((id) => !known.has(id)).map((id) => ({ value: id, label: t("channel.gone") })) : [];
  return (
    <Select
      mode="multiple"
      aria-label={t("rule.channels")}
      style={{ width: "100%" }}
      status={wrong ? "error" : undefined}
      value={found.data ? value : []}
      loading={found.isFetching}
      onChange={onChange}
      optionFilterProp="label"
      placeholder={t("rule.pickChannels")}
      notFoundContent={waiting(found) ?? (rows.length ? t("common.nothingFound") : <NoChannels manages={!!me?.channels} />)}
      options={[...rows.map((c) => ({ value: c.channel_uuid, label: c.usable ? c.name : t("channel.unusable", { name: c.name }) })), ...gone]}
    />
  );
}

function NoChannels({ manages }: { manages: boolean }) {
  return manages ? <Link href="/channels">{t("channel.createFirst")}</Link> : <>{t("channel.askToCreate")}</>;
}
