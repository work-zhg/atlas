"use client";

import { useQuery } from "@tanstack/react-query";
import { Alert, Checkbox, Tag } from "antd";

import { api, SystemIcon } from "@atlas/ops-ui";

import type { SetupItem, SetupOutcome } from "@/lib/types";

export type SetupSelection = Record<string, Record<string, boolean>>;

export const SETUP_STATUS: Record<SetupOutcome["status"], { label: string; color: string }> = {
  DONE: { label: "做了", color: "success" },
  SKIPPED: { label: "跳过", color: "warning" },
  ALREADY: { label: "以前做过", color: "default" },
};

export function useSetupItems() {
  return useQuery({
    queryKey: ["setup-items"],
    queryFn: () => api.get("/setup/items"),
    staleTime: 60_000,
  });
}

export function defaultSelection(items: SetupItem[]): SetupSelection {
  const out: SetupSelection = {};
  for (const i of items) (out[i.system] ??= {})[i.code] = i.default_on;
  return out;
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
  const systems = [...new Map(items.map((i) => [i.system, i.system_name])).entries()];
  const on = (i: SetupItem) => value[i.system]?.[i.code] ?? i.default_on;
  return (
    <div>
      {systems.map(([code, name]) => (
        <div key={code} style={{ marginBottom: 10 }}>
          <div className="ops-row" style={{ gap: 6, marginBottom: 4 }}>
            <SystemIcon code={code} size={18} />
            <b>{name}</b>
          </div>
          {items
            .filter((i) => i.system === code)
            .map((i) => (
              <div key={i.code} style={{ marginLeft: 24, marginBottom: 4 }}>
                <Checkbox
                  checked={on(i)}
                  disabled={disabled}
                  onChange={(e) => onChange({ ...value, [code]: { ...(value[code] ?? {}), [i.code]: e.target.checked } })}
                >
                  {i.name}
                </Checkbox>
                {i.description && <div className="ops-sub" style={{ marginLeft: 24 }}>{i.description}</div>}
              </div>
            ))}
        </div>
      ))}
      {!items.length && <div className="ops-sub">各系统都没有初始化项：开通只建空租户</div>}
      {!!unavailable?.length && (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 8 }}
          message={`暂时问不到 ${unavailable.join("、")} 的初始化项：开通时它们按自己的默认值做`}
        />
      )}
    </div>
  );
}

export function SetupReport({ result, items }: { result: Record<string, unknown> | null | undefined; items?: SetupItem[] }) {
  const setup = (result?.setup ?? []) as SetupOutcome[];
  if (!Array.isArray(setup) || !setup.length) return null;
  const name = (code: string) => items?.find((i) => i.code === code)?.name ?? code;
  return (
    <div style={{ marginTop: 4 }}>
      {setup.map((o) => (
        <div key={o.item} className="ops-sub" style={{ display: "flex", gap: 6, alignItems: "baseline" }}>
          <span>{name(o.item)}：</span>
          <Tag color={SETUP_STATUS[o.status].color} style={{ marginInlineEnd: 0 }}>
            {SETUP_STATUS[o.status].label}
          </Tag>
          {o.note && <span>{o.note}</span>}
        </div>
      ))}
    </div>
  );
}
