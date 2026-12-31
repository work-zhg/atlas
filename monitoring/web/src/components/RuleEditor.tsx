"use client";

import type { Engine, RuleDef, RuleOut, RuleProblemOut, RuleRisingOut, RuleRunOut } from "@atlas/api-types/monitoring";
import { errorText, PageHead, RowActions, useDebounced, useLeaveGuard } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { wrongLine } from "@atlas/views-ui";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { judge, useJudged } from "@/lib/hooks";
import { blank, fingerprint, problemsOf, withColumns } from "@/lib/rule";
import { type Sample, withSample } from "@/lib/samples";
import { useRun } from "@/lib/useRun";

import styles from "./biz.module.css";
import { AdvancedCard, ColumnsCard, NoteCard } from "./cards";
import { ConditionsCard } from "./ConditionsCard";
import { PublishModal } from "./PublishModal";
import { QueryCard } from "./QueryCard";
import { useRuleActions } from "./ruleActions";
import { RuleTags } from "./tags";
import { VersionsDrawer } from "./VersionsDrawer";

type Saving = "draft" | "publish";

const NOTHING: RuleRunOut = { columns: [], rows: [], more: false, ms: 0, data_until: null, executed: null, unpriced: [] };

export interface Start {
  engine: Engine;
  definition: RuleDef;
}

export function RuleEditor({ rule, start, startOf, onDirty }: { rule: RuleOut | null; start: Start; startOf?: (engine: Engine) => RuleDef; onDirty?: (dirty: boolean) => void }) {
  const router = useRouter();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const actions = useRuleActions();
  const { ran, running, run, clear } = useRun();
  const [engine, setEngine] = useState(start.engine);
  const [definition, setDefinition] = useState(start.definition);
  const [problems, setProblems] = useState<RuleProblemOut[]>([]);
  const [saving, setSaving] = useState<Saving | null>(null);
  const [rising, setRising] = useState<RuleRisingOut | null>(null);
  const [versions, setVersions] = useState(false);
  const [left, setLeft] = useState(false);

  const dirty = !left && fingerprint(definition) !== fingerprint(start.definition);
  useLeaveGuard(dirty);
  useEffect(() => onDirty?.(dirty), [dirty, onDirty]);

  const stale = !ran || ran.query !== definition.query || ran.engine !== engine;
  const settled = useDebounced(definition, 400);
  const judged = useJudged(
    ran?.result ? { askedAt: ran.askedAt, engine: ran.engine, definition: { ...settled, query: ran.query }, result: ran.result, rule_uuid: rule?.rule_uuid ?? null } : null,
  );
  const verdict = ran?.result ? judged.data : undefined;

  const change = (next: RuleDef) => {
    setDefinition(next);
    setProblems([]);
  };

  const ask = async (from: Engine, query: string) => {
    if (!query.trim()) return null;
    const found = await run(from, query);
    if (found.result) setDefinition((held) => (held.query === found.query ? withColumns(held, found.result!) : held));
    return found;
  };

  useEffect(() => {
    void ask(start.engine, start.definition.query);
  }, []);

  const switchTo = (next: Engine) => {
    const fresh = startOf?.(next) ?? blank(next, "");
    setEngine(next);
    change({ ...fresh, name: definition.name });
    clear();
    void ask(next, fresh.query);
  };

  const take = (sample: Sample) => {
    const next = withSample(definition, sample);
    change(next);
    void ask(engine, next.query);
  };

  const refused = (e: unknown) => {
    if (e instanceof ApiError) setProblems(problemsOf(e.details));
    const line = wrongLine(e);
    message.error(errorText(e as Error, line ? t("rule.atLine", { line }) : ""));
  };

  const save = async (how: Saving, body: RuleDef = definition) => {
    setSaving(how);
    try {
      const publish = how === "publish";
      if (rule) await api.put(`/rules/${rule.rule_uuid}`, { engine, definition: body, publish, revision: rule.revision });
      else await api.post("/rules", { engine, definition: body, publish });
      setLeft(true);
      message.success(publish ? t("rule.published") : t("rule.draftSaved"));
      void qc.invalidateQueries();
      router.push("/rules");
    } catch (e) {
      setRising(null);
      refused(e);
    } finally {
      setSaving(null);
    }
  };

  const publish = async () => {
    setSaving("publish");
    try {
      const now = stale || !ran.result ? await ask(engine, definition.query) : ran;
      if (now?.error) return refused(now.error);
      const body = now?.result ? withColumns(definition, now.result) : definition;
      const found = await judge({ engine, definition: body, result: now?.result ?? NOTHING, rule_uuid: rule?.rule_uuid ?? null });
      const [wrong] = found.problems;
      if (wrong) {
        setProblems(found.problems);
        message.error(wrong.message);
      } else if (found.rising.count) {
        setRising(found.rising);
      } else {
        await save("publish", body);
      }
    } catch (e) {
      refused(e);
    } finally {
      setSaving(null);
    }
  };

  const more = rule ? actions(rule, { versions: () => setVersions(true), gone: () => router.push("/rules") }).filter((a) => a && a.key !== "copy") : [];

  return (
    <>
      <PageHead
        back="/rules"
        title={rule?.name ?? t("rule.new")}
        tags={
          rule && (
            <>
              <RuleTags rule={rule} />
              {rule.builtin && <Tag>{t("common.builtIn")}</Tag>}
            </>
          )
        }
        extra={
          <>
            <Button loading={saving === "draft"} disabled={saving !== null} onClick={() => void save("draft")}>
              {t("rule.saveDraft")}
            </Button>
            <Button type="primary" loading={saving === "publish"} disabled={saving !== null} onClick={() => void publish()}>
              {t("common.publish")}
            </Button>
            {more.length > 0 && <RowActions items={more} />}
          </>
        }
      />
      {rule?.trouble && <Alert className={styles.notice} type="warning" showIcon message={rule.trouble} />}
      <div className={styles.stack}>
        <QueryCard
          definition={definition}
          engine={engine}
          problems={problems}
          ran={ran}
          running={running}
          stale={stale}
          verdict={verdict}
          onChange={change}
          onEngine={rule ? undefined : switchTo}
          onRun={() => void ask(engine, definition.query)}
          onSample={take}
        />
        <div className={styles.editor}>
          <div className={styles.stack}>
            <ColumnsCard definition={definition} ran={!!ran?.result} onChange={change} />
            <ConditionsCard definition={definition} engine={engine} builtin={!!rule?.builtin} ran={!!ran?.result} verdict={verdict} problems={problems} onChange={change} />
            <AdvancedCard definition={definition} onChange={change} />
          </div>
          <div className={styles.aside}>
            <NoteCard note={verdict?.note ?? null} />
          </div>
        </div>
      </div>
      {rising && <PublishModal rising={rising} busy={saving === "publish"} onPublish={() => void save("publish")} onClose={() => setRising(null)} />}
      {versions && rule && <VersionsDrawer id={rule.rule_uuid} onClose={() => setVersions(false)} />}
    </>
  );
}
