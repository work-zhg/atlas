"use client";

import { api } from "@atlas/ops-ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Checkbox, Tag } from "antd";

import { t } from "@/i18n";
import type { SetupItem, SetupOutcome } from "@/lib/types";

export type SetupSelection = Record<string, Record<string, boolean>>;

const OUTCOME: Record<SetupOutcome["status"], { label: string; color: string }> = {
  DONE: { label: t("common.completed"), color: "success" },
  SKIPPED: { label: t("setup.skipped"), color: "warning" },
  ALREADY: { label: t("setup.exists"), color: "default" },
};

export function useSetupItems() {
  return useQuery({ queryKey: ["setup-items"], queryFn: () => api.get("/setup/items"), staleTime: 60_000 });
}

export function SetupSwitches({
  items,
  unavailable,
  value,
  onChange,
  disabled,
}: {
  items: SetupItem[];
  unavailable?: string[];
  value: SetupSelection;
  onChange: (v: SetupSelection) => void;
  disabled?: boolean;
}) {
  return (
    <div className="ops-checks">
      {items.map((i) => (
        <Checkbox
          key={`${i.system}.${i.code}`}
          checked={value[i.system]?.[i.code] ?? i.default_on}
          disabled={disabled}
          onChange={(e) => onChange({ ...value, [i.system]: { ...value[i.system], [i.code]: e.target.checked } })}
        >
          {i.name}
        </Checkbox>
      ))}
      {!items.length && <span className="ops-muted">{t("setup.none")}</span>}
      {!!unavailable?.length && <Alert type="warning" showIcon message={t("setup.unavailable", { names: unavailable.join(t("common.listSeparator")) })} />}
    </div>
  );
}

export function SetupReport({ result, items }: { result: Record<string, unknown> | null | undefined; items?: SetupItem[] }) {
  const setup = result?.setup;
  if (!Array.isArray(setup)) return null;
  return (
    <>
      {(setup as SetupOutcome[]).map((o) => (
        <div key={o.item} className="ops-row ops-sub">
          {items?.find((i) => i.code === o.item)?.name ?? o.item}
          <Tag color={OUTCOME[o.status].color}>{OUTCOME[o.status].label}</Tag>
          {o.note}
        </div>
      ))}
    </>
  );
}
