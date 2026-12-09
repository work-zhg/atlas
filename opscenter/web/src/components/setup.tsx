"use client";

/**
 * 新租户初始化（c4-model/opscenter/design-tenant-setup.html）：各系统的初始化项、开关、结果。
 * 开通租户、注册方案、补做初始化、操作记录、「系统 › 新租户初始化」页共用。
 *
 * ★ 初始化项由各系统定义（运营中心汇总），开关按「系统 → 项 → 开 / 关」给；没给的项按它的默认值。
 * ★ 结果只有每一项做没做、为什么没做：运营中心看不到企业里建出来的东西。
 */
import { useQuery } from "@tanstack/react-query";
import { Alert, Checkbox, Tag } from "antd";

import { SystemIcon } from "@/components/common";
import { api } from "@/lib/api";

export interface SetupItem {
  system: string;
  system_name: string;
  code: string;
  name: string;
  description: string;
  default_on: boolean;
}

/** {系统编码: {初始化项: 开 / 关}} */
export type SetupSelection = Record<string, Record<string, boolean>>;

export interface SetupOutcome {
  item: string;
  /** DONE 做了 / SKIPPED 跳过（附原因）/ ALREADY 以前做过 */
  status: "DONE" | "SKIPPED" | "ALREADY";
  note: string;
}

export const SETUP_STATUS: Record<SetupOutcome["status"], { label: string; color: string }> = {
  DONE: { label: "做了", color: "success" },
  SKIPPED: { label: "跳过", color: "warning" },
  ALREADY: { label: "以前做过", color: "default" },
};

export function useSetupItems() {
  return useQuery({
    queryKey: ["setup-items"],
    queryFn: () => api.get<{ items: SetupItem[]; unavailable: string[] }>("/setup/items"),
    staleTime: 60_000,
  });
}

/** 每一项都按默认值 */
export function defaultSelection(items: SetupItem[]): SetupSelection {
  const out: SetupSelection = {};
  for (const i of items) (out[i.system] ??= {})[i.code] = i.default_on;
  return out;
}

/** 按系统分组列出初始化项，逐项勾选。value 里没写的项按默认值显示 */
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

/** 一步「创建」里各项的结果（操作记录里每一步下面） */
export function SetupReport({ result, items }: { result: Record<string, unknown> | null | undefined; items?: SetupItem[] }) {
  const setup = (result?.setup ?? []) as SetupOutcome[];
  if (!Array.isArray(setup) || !setup.length) return null;
  const name = (code: string) => items?.find((i) => i.code === code)?.name ?? code;
  return (
    <div style={{ marginTop: 4 }}>
      {setup.map((o) => (
        <div key={o.item} className="ops-sub" style={{ display: "flex", gap: 6, alignItems: "baseline" }}>
          <span>{name(o.item)}：</span>
          <Tag color={SETUP_STATUS[o.status]?.color} style={{ marginInlineEnd: 0 }}>
            {SETUP_STATUS[o.status]?.label ?? o.status}
          </Tag>
          {o.note && <span>{o.note}</span>}
        </div>
      ))}
    </div>
  );
}
