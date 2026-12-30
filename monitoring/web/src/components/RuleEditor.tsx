"use client";

import type { CatalogOut, RuleOut, RulePreviewOut, RuleProblemOut } from "@atlas/api-types/monitoring";
import { errorText, PageHead, RowActions, useDebounced, useLeaveGuard } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useMe, usePreview } from "@/lib/hooks";
import { blank, problemsOf, subjectOf } from "@/lib/rule";

import styles from "./biz.module.css";
import { DataLate } from "./data";
import { PublishModal } from "./PublishModal";
import { useRuleActions } from "./ruleActions";
import { RuleForm } from "./RuleForm";
import { OBJECTS_SHOWN, RulePreview } from "./RulePreview";
import { RuleTags } from "./tags";
import { VersionsDrawer } from "./VersionsDrawer";

type Saving = "draft" | "publish";

export function RuleEditor({ rule, catalog, onDirty }: { rule: RuleOut | null; catalog: CatalogOut; onDirty?: (dirty: boolean) => void }) {
  const router = useRouter();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const actions = useRuleActions();
  const { data: me } = useMe();
  const metrics = catalog.metrics.filter((m) => m.key === rule?.definition.metric || me?.categories.some((c) => c.manage && c.key === m.category));
  const [opened] = useState(() => rule?.definition ?? blank(metrics[0]?.key ?? ""));
  const [definition, setDefinition] = useState(opened);
  const [problems, setProblems] = useState<RuleProblemOut[]>([]);
  const [saving, setSaving] = useState<Saving | null>(null);
  const [rising, setRising] = useState<RulePreviewOut["rising"] | null>(null);
  const [versions, setVersions] = useState(false);
  const [shown, setShown] = useState({ subject: "", chosen: "", page: 1 });
  const [left, setLeft] = useState(false);

  const readOnly = rule ? !rule.category.manage : false;
  const differs = (now: typeof definition) => JSON.stringify(now) !== JSON.stringify(opened);
  const dirty = !left && differs(definition);
  useLeaveGuard(dirty && !readOnly);

  const settled = useDebounced(definition, 500);
  const subject = subjectOf(settled);
  const { chosen, page } = shown.subject === subject ? shown : { chosen: "", page: 1 };
  const preview = usePreview({ definition: settled, rule_uuid: rule?.rule_uuid ?? null, chosen, offset: (page - 1) * OBJECTS_SHOWN });

  const change = (next: typeof definition) => {
    setDefinition(next);
    onDirty?.(differs(next));
    setProblems([]);
  };

  const refused = (e: unknown) => {
    if (e instanceof ApiError) setProblems(problemsOf(e.details));
    message.error(errorText(e as Error));
  };

  const save = async (how: Saving) => {
    setSaving(how);
    try {
      const publish = how === "publish";
      if (rule) await api.put(`/rules/${rule.rule_uuid}`, { definition, publish, revision: rule.revision });
      else await api.post("/rules", { definition, publish });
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
      const found = await api.post("/rules/preview", { definition, rule_uuid: rule?.rule_uuid ?? null });
      const [first] = found.problems;
      if (first) {
        setProblems(found.problems);
        message.error(first.message);
      } else if (found.rising.count) {
        setRising(found.rising);
      } else {
        await save("publish");
      }
    } catch (e) {
      if (!(e instanceof ApiError) || e.status < 500) return refused(e);
      modal.confirm({ title: t("rule.publish"), content: t("rule.publishBlind"), okText: t("common.publish"), onOk: () => save("publish") });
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
        tags={rule && <RuleTags rule={rule} />}
        extra={
          !readOnly && (
            <>
              <Button loading={saving === "draft"} disabled={saving !== null} onClick={() => void save("draft")}>
                {t("rule.saveDraft")}
              </Button>
              <Button type="primary" loading={saving === "publish"} disabled={saving !== null} onClick={() => void publish()}>
                {t("common.publish")}
              </Button>
              {more.length > 0 && <RowActions items={more} />}
            </>
          )
        }
      />
      <DataLate data={preview.data ?? catalog.data} />
      <div className={styles.editor}>
        <div className={styles.column}>
          <RuleForm value={definition} onChange={change} catalog={catalog} metrics={metrics} problems={problems} gap={preview.data?.gap ?? null} readOnly={readOnly} />
        </div>
        <div className={styles.preview}>
          <RulePreview
            definition={settled}
            metric={catalog.metrics.find((m) => m.key === settled.metric)}
            result={preview}
            page={page}
            onPage={(next) => setShown({ subject, chosen, page: next })}
            onChoose={(key) => setShown({ subject, chosen: key, page })}
          />
        </div>
      </div>
      {rising && (
        <PublishModal rising={rising} dimension={catalog.metrics.find((m) => m.key === definition.metric)?.dimensions.find((d) => d.key === definition.group)?.title} busy={saving === "publish"} onPublish={() => void save("publish")} onClose={() => setRising(null)} />
      )}
      {versions && rule && <VersionsDrawer id={rule.rule_uuid} onClose={() => setVersions(false)} />}
    </>
  );
}
