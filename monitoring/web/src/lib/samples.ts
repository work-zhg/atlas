import type { Column, Engine, RuleDef } from "@atlas/api-types/monitoring";

import { t } from "../i18n";

import queries from "./samples.json";

type Key = keyof typeof queries;
type Named = Record<string, [title: string, unit: string]>;

export interface Sample {
  key: Key;
  engine: Engine;
  title: string;
  query: string;
  when: string;
  hold: number;
  columns: Named;
}

const CALLS: Named = { calls: [t("column.calls"), t("unit.times")] };
const FAILURE: Named = { failure_rate: [t("column.failureRate"), "%"], ...CALLS };
const PERCENT: Named = { value: [t("column.failureRate"), "%"] };

const NAMED: Record<Key, { title: string; columns: Named }> = {
  tenantSurge: { title: t("sample.tenantSurge"), columns: { yesterday: [t("column.costYesterday"), t("unit.yuan")], average: [t("column.costAverage"), t("unit.yuan")] } },
  tenantStopped: { title: t("sample.tenantStopped"), columns: { yesterday: [t("column.callsYesterday"), t("unit.times")], average: [t("column.callsAverage"), t("unit.times")] } },
  tenantCost: { title: t("sample.tenantCost"), columns: {} },
  everyoneFailure: { title: t("sample.everyoneFailure"), columns: { ...FAILURE, companies: [t("column.companies"), ""] } },
  everyoneMonth: { title: t("sample.everyoneMonth"), columns: {} },
  deptMonth: { title: t("sample.deptMonth"), columns: {} },
  personDay: { title: t("sample.personDay"), columns: {} },
  callsDay: { title: t("sample.callsDay"), columns: CALLS },
  modelFailure: { title: t("sample.modelFailure"), columns: FAILURE },
  modelSeconds: { title: t("sample.modelSeconds"), columns: { seconds: [t("column.seconds"), t("unit.seconds")] } },
  modelSlowest: { title: t("sample.modelSlowest"), columns: { seconds: [t("column.slowest"), t("unit.seconds")], ...CALLS } },
  agentTokens: { title: t("sample.agentTokens"), columns: { tokens: [t("column.tokens"), t("unit.tenThousand")] } },
  failureReason: { title: t("sample.failureReason"), columns: { failures: [t("column.failures"), t("unit.times")], people: [t("column.people"), ""] } },
  callsFailing: { title: t("sample.callsFailing"), columns: PERCENT },
  requestsFailing: { title: t("sample.requestsFailing"), columns: PERCENT },
  requestsSlow: { title: t("sample.requestsSlow"), columns: { value: [t("column.slowest"), t("unit.seconds")] } },
  requestsWaiting: { title: t("sample.requestsWaiting"), columns: { value: [t("column.requests"), ""] } },
  diskUsed: { title: t("sample.diskUsed"), columns: { value: [t("column.used"), "%"] } },
};

const SAMPLES: Sample[] = (Object.keys(queries) as Key[]).map((key) => {
  const { engine, query, when, ...rest } = queries[key];
  return { key, engine: engine as Engine, query, when, hold: "hold" in rest ? rest.hold : 0, ...NAMED[key] };
});

const viewOf = (query: string) => /\bFROM\s+(\w+)/.exec(query)?.[1] ?? "";

export const samplesFor = (engine: Engine, readable: string[]) =>
  SAMPLES.filter((one) => one.engine === engine && (engine === "promql" || readable.includes(viewOf(one.query))));

const columnsOf = (named: Named): Column[] =>
  Object.entries(named).map(([name, [title, unit]]) => ({ name, kind: "number", title, unit, titles: {}, units: {} }));

export function withSample(rule: RuleDef, { title, query, when, hold, columns }: Sample): RuleDef {
  const [first] = rule.conditions;
  return {
    ...rule,
    name: rule.name || title,
    query,
    columns: columnsOf(columns),
    conditions: [{ level: first?.level ?? "warning", channels: first?.channels ?? [], when, hold_minutes: hold }],
  };
}
