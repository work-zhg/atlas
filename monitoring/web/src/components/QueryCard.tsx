"use client";

import type { Engine, RuleDef, RuleJudgeOut, RuleProblemOut } from "@atlas/api-types/monitoring";
import { Icon } from "@atlas/ui";
import { MetricFields, QueryEditor, type QueryEditorHandle, ResultPane, useViews, ViewFields, Workbench, wrongLine } from "@atlas/views-ui";
import { Alert, Button, Card, Form, Input, Segmented, Tag } from "antd";
import { useRef, useState } from "react";

import { t } from "@/i18n";
import { ENDPOINT } from "@/lib/api";
import { useMe } from "@/lib/hooks";
import { hitsFirst, problemAt, titleOf, unitOf } from "@/lib/rule";
import type { Sample } from "@/lib/samples";
import type { Ran } from "@/lib/useRun";

import styles from "./biz.module.css";
import { SamplesDrawer } from "./SamplesDrawer";
import { LevelTag } from "./tags";

export interface QueryCardProps {
  definition: RuleDef;
  engine: Engine;
  problems: RuleProblemOut[];
  ran: Ran | null;
  running: boolean;
  stale: boolean;
  verdict: RuleJudgeOut | undefined;
  onChange: (next: RuleDef) => void;
  onEngine?: (next: Engine) => void;
  onRun: () => void;
  onSample: (sample: Sample) => void;
}

const NAME_MOST = 60;
const ENGINES: Engine[] = ["sql", "promql"];
const PRICES = `${process.env.NEXT_PUBLIC_AGENT_UI_BASE ?? "/atlas-ui"}/models/market`;

export function QueryCard({ definition, engine, problems, ran, running, stale, verdict, onChange, onEngine, onRun, onSample }: QueryCardProps) {
  const { data: me } = useMe();
  const { data: found } = useViews(ENDPOINT);
  const editor = useRef<QueryEditorHandle>(null);
  const [samples, setSamples] = useState(false);
  const [picked, setPicked] = useState<string>();
  const views = found?.data.filter((v) => v.readable) ?? [];
  const used = views.find((v) => new RegExp(`\\b${v.name}\\b`, "i").test(definition.query))?.name;
  const insert = (name: string) => editor.current?.insert(name);
  const empty = !definition.query.trim();
  const wrongName = problemAt(problems, "name");
  const wrongQuery = problemAt(problems, "query");

  return (
    <Card
      title={t("rule.query")}
      extra={
        <span className={styles.footer}>
          <Button onClick={() => setSamples(true)}>{t("sample.list")}</Button>
          <Button icon={<Icon name="play" size={13} />} loading={running} disabled={empty} title={empty ? t("rule.writeFirst") : undefined} onClick={onRun}>
            {t("rule.run")}
          </Button>
        </span>
      }
    >
      <Form layout="vertical" component="div" className={styles.basics}>
        <Form.Item required label={t("rule.name")} validateStatus={wrongName ? "error" : undefined} help={wrongName} className={styles.ruleName}>
          <Input
            value={definition.name}
            maxLength={NAME_MOST}
            placeholder={me?.platform ? t("rule.nameExamplePlatform") : t("rule.nameExample")}
            aria-label={t("rule.name")}
            onChange={(e) => onChange({ ...definition, name: e.target.value })}
          />
        </Form.Item>
        {me?.platform && (
          <Form.Item label={t("rule.source")}>
            <Segmented<Engine>
              value={engine}
              onChange={onEngine}
              options={ENGINES.map((value) => {
                const off = !onEngine || (value === "sql" && found !== undefined && !views.length);
                return { value, disabled: off && value !== engine, label: <span title={off && onEngine ? t("rule.noViews") : undefined}>{value === "sql" ? t("rule.fromViewsSql") : t("rule.fromMetricsPromql")}</span> };
              })}
            />
          </Form.Item>
        )}
      </Form>
      <Workbench side={engine === "promql" ? <MetricFields endpoint={ENDPOINT} onPick={insert} /> : <ViewFields views={views} value={picked ?? used} onChange={setPicked} onPick={insert} />}>
        <QueryEditor
          ref={editor}
          language={engine}
          value={definition.query}
          label={t("rule.query")}
          wrongLine={stale ? undefined : wrongLine(ran?.error)}
          onChange={(query) => onChange({ ...definition, query })}
          onRun={onRun}
        />
        {wrongQuery && <Alert type="error" showIcon banner message={wrongQuery} />}
        <Result definition={definition} engine={engine} ran={ran} running={running} stale={stale} verdict={verdict} />
      </Workbench>
      {samples && (
        <SamplesDrawer
          engine={engine}
          views={views.map((v) => v.name)}
          onUse={(sample) => {
            setSamples(false);
            setPicked(undefined);
            onSample(sample);
          }}
          onClose={() => setSamples(false)}
        />
      )}
    </Card>
  );
}

function Result({ definition, engine, ran, running, stale, verdict }: Pick<QueryCardProps, "definition" | "engine" | "ran" | "running" | "stale" | "verdict">) {
  const { conditions } = definition;
  const held = new Map(definition.columns.map((c) => [c.name, c]));
  const levels = verdict?.levels.length === ran?.result?.rows.length ? verdict?.levels : undefined;
  const judging = levels && conditions.some((c, i) => c.when.trim() && !problemAt(verdict?.problems ?? [], `conditions.${i}.when`));
  const hits = levels?.filter(Boolean).length ?? 0;
  const free = ran?.result?.unpriced ?? [];
  return (
    <ResultPane
      language={engine}
      running={running}
      stale={stale}
      error={ran?.error}
      result={
        ran?.result
          ? {
              ...ran.result,
              columns: ran.result.columns.map((c) => {
                const shown = held.get(c.name) ?? c;
                return { name: c.name, number: c.kind === "number", title: titleOf(shown), unit: unitOf(shown) };
              }),
              until: ran.result.data_until,
              askedAt: ran.askedAt,
            }
          : null
      }
      tags={judging && (hits ? <Tag color="error">{t("preview.rowsReached", { count: hits })}</Tag> : <Tag>{t("preview.notReached")}</Tag>)}
      notice={
        free.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message={t("result.unpriced", { models: free.join(t("common.listSeparator")) })}
            action={
              <a href={PRICES} target="_blank" rel="noopener">
                {t("result.setPrice")}
              </a>
            }
          />
        )
      }
      mark={judging ? { title: t("level.title"), of: (row) => (levels[row] ? <LevelTag level={levels[row]} /> : "—") } : undefined}
      order={judging ? hitsFirst(levels) : undefined}
    />
  );
}
