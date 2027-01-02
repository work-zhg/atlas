"use client";

import { errorText, Icon } from "@atlas/ui";
import { App as AntdApp, Button, Tag } from "antd";
import { useState } from "react";

import { useRetest, useSkillDescription } from "@/api/descriptions";
import { useDescribeSkill, useDraftActions } from "@/api/skill-app";
import type { Draft, Finding, SkillVersion } from "@/api/skill-types";
import { Block, Flow, Fold, Heading, Notice, type Step } from "@/components/flow/Flow";
import { DescriptionBox } from "@/features/descriptions/DescriptionBox";
import { t } from "@/i18n";
import { useAskReason } from "./AskReason";
import { Files, OtherChecks, otherNote, type Place, RiskCard } from "./CheckPanels";
import { DraftChecking } from "./DraftChecking";
import { FileModal } from "./FileModal";
import { nameIn } from "./names";
import styles from "./skills.module.css";
import { useCheckWords } from "./useCheckWords";

const MINE = "/skills/mine";
const keyOf = (one: Finding) => `${one.path}:${one.id}`;

interface DraftEditorProps {
  draft: Draft;
  steps: readonly Step[];
  onReupload: () => void;
  onDrop: () => void;
  onPublished: (version: SkillVersion, question?: string) => void;
}

function useSettled(draft: Draft): { shown?: Draft; fixed: Finding[] } {
  const [seen, setSeen] = useState<{ shown?: Draft; fixed: Finding[] }>({ fixed: [] });
  if (draft.stage === "checking" || draft === seen.shown) return seen;
  const left = new Set([...draft.check.risks, ...draft.check.approved].map(keyOf));
  const gone = (seen.shown?.check.risks ?? []).filter((one) => !left.has(keyOf(one)));
  const next = { shown: draft, fixed: [...seen.fixed.filter((one) => !left.has(keyOf(one))), ...gone] };
  setSeen(next);
  return next;
}

export function DraftEditor({ draft: now, steps, onReupload, onDrop, onPublished }: DraftEditorProps) {
  const { slug } = now;
  const { message } = AntdApp.useApp();
  const ask = useAskReason();
  const words = useCheckWords();
  const actions = useDraftActions(slug);
  const describe = useDescribeSkill(slug);
  const testQ = useSkillDescription(slug);
  const retest = useRetest();
  const { shown: draft, fixed } = useSettled(now);
  const [opened, setOpened] = useState<Place>();
  const [fixing, setFixing] = useState("");

  const failed = (e: unknown) => void message.error(errorText(e as Error));
  const tools = (
    <>
      {now.origin === "upload" && <a onClick={onReupload}>{t("draft.reupload")}</a>}
      <a onClick={onDrop}>{t("draft.delete")}</a>
    </>
  );
  const at = steps.length - 1;
  if (!draft)
    return (
      <Flow title={slug} back={MINE} extra={<span className={styles.links}>{tools}</span>} steps={{ names: steps, current: 1 }}>
        <DraftChecking draft={now} test={testQ.data} />
      </Flow>
    );

  const checking = now.stage === "checking";
  const ready = !checking && draft.stage === "ready";
  const { risks, unfinished } = draft.check;
  const who = nameIn(draft.people);
  const test = testQ.data;
  const unclear = (!!test?.suggestion && !test.score?.good) || (!!test && draft.description.length > test.limit);

  const fix = (one: Finding) => {
    setFixing(keyOf(one));
    actions.fix.mutate([{ path: one.path, id: one.id }], { onError: failed });
  };
  const publish = () => {
    const question = test?.questions?.find((one) => one.should_use && one.current?.used)?.text;
    actions.publish.mutate(undefined, { onSuccess: (version) => onPublished(version, question), onError: failed });
  };
  const submit = () =>
    ask({
      title: t("draft.askApproval"),
      label: t("draft.approvalReason"),
      placeholder: t("draft.approvalReasonHint"),
      required: true,
      okText: t("draft.submitApproval"),
      about: (
        <>
          <div className={styles.muted}>{t("draft.approvalAbout")}</div>
          <ul className={styles.problems}>
            {risks.map((one) => (
              <li key={keyOf(one)}>
                {words(one.item).title} <span className={styles.mono}>{one.line > 0 ? t("draft.place", { path: one.path, line: one.line }) : one.path}</span>
              </li>
            ))}
            {unfinished.map((one) => (
              <li key={`${one.path}:${one.item}`}>{t("draft.notChecked", { name: words(one.item).name, path: one.path })}</li>
            ))}
          </ul>
        </>
      ),
      onSubmit: (reason) => actions.submit.mutateAsync(reason),
    });

  const note = checking
    ? t("draft.rechecking")
    : ready
      ? draft.in_use !== null
        ? t("draft.nextTurn")
        : t("draft.everyoneCanUse")
      : risks.length > 0
        ? t("draft.risksNotFixed", { count: risks.length })
        : t("draft.cantPublishYet");

  return (
    <Flow
      title={slug}
      back={MINE}
      extra={<span className={styles.links}>{tools}</span>}
      steps={{ names: steps, current: ready ? at : Math.min(1, at - 1) }}
      foot={
        <>
          <span>{note}</span>
          {!ready && (
            <Button disabled={checking} onClick={submit}>
              {t("draft.publishUnfixed")}
            </Button>
          )}
          <Button type="primary" disabled={!ready} loading={actions.publish.isPending} onClick={publish}>
            {t("common.publish")}
          </Button>
        </>
      }
    >
      <Verdict draft={draft} by={who(draft.reviewed_by ?? "")} busy={actions.recheck.isPending || checking} onRecheck={() => actions.recheck.mutate(undefined, { onError: failed })} />

      {(risks.length > 0 || fixed.length > 0) && <Heading>{t("draft.risks")}</Heading>}
      {risks.map((one, i) => (
        <RiskCard
          key={keyOf(one)}
          risk={one}
          number={i + 1}
          busy={fixing === keyOf(one) && (actions.fix.isPending || checking)}
          disabled={checking || actions.fix.isPending}
          onOpen={setOpened}
          onFix={() => fix(one)}
        />
      ))}
      {fixed.map((one) => (
        <div key={keyOf(one)} className={styles.fixed}>
          <Icon name="check" size={14} />
          <b>{words(one.item).title}</b>
          <span className={styles.mono}>{one.path}</span>
          <em>{t("draft.fixed")}</em>
        </div>
      ))}

      <Heading extra={unclear && <Tag>{t("draft.optionalFix")}</Tag>}>{t("common.description")}</Heading>
      <Block>
        <p className={styles.intro}>{t("description.whyItMatters")}</p>
        <DescriptionBox
          key={slug}
          result={test}
          error={testQ.error}
          text={now.description}
          adopted={t("draft.adopted")}
          onSave={(text) => describe.mutateAsync(text)}
          onRetry={() => (testQ.error ? void testQ.refetch() : retest.skill.mutate(slug, { onError: failed }))}
        />
      </Block>

      <Fold title={t("draft.otherChecks")} note={otherNote(draft.check)}>
        <OtherChecks check={draft.check} onOpen={setOpened} />
      </Fold>
      <Fold title={t("common.files")} note={t("draft.filesEditable", { count: now.files.length })}>
        <Files files={now.files} of={{ slug, draft: now.updated_at }} onOpen={setOpened} />
      </Fold>

      {opened && (
        <FileModal
          file={{ slug, path: opened.path, draft: now.updated_at }}
          line={opened.line}
          risks={risks.filter((one) => one.path === opened.path && one.line > 0)}
          onSave={(text) => actions.edit.mutateAsync({ path: opened.path, text })}
          onClose={() => setOpened(undefined)}
        />
      )}
    </Flow>
  );
}

interface VerdictProps {
  draft: Draft;
  by: string;
  busy: boolean;
  onRecheck: () => void;
}

function Verdict({ draft, by, busy, onRecheck }: VerdictProps) {
  const words = useCheckWords();
  const { risks, unfinished } = draft.check;
  if (draft.stage === "ready") {
    const approved = !!draft.reviewed_by && !draft.review_note;
    return <Notice tone="good" title={approved ? t("draft.approvedBy", { name: by }) : t("draft.checkedReady")} />;
  }
  const names = [...new Set(unfinished.map((one) => words(one.item).name))].join(t("common.listSeparator"));
  const reasons = [...new Set(unfinished.map((one) => (one.too_large ? t("draft.tooLarge", { path: one.path }) : one.reason)).filter(Boolean))];
  return (
    <>
      {draft.review_note ? (
        <Notice tone="stop" title={t("draft.notApproved")}>
          {t("draft.rejectedBy", { name: by, note: draft.review_note })}
        </Notice>
      ) : (
        risks.length > 0 && (
          <Notice tone="stop" title={t("draft.risksFound", { count: risks.length })}>
            {t("draft.risksHint")}
          </Notice>
        )
      )}
      {unfinished.length > 0 && (
        <Notice
          tone="warn"
          title={t("draft.unfinishedLeft", { count: new Set(unfinished.map((one) => one.item)).size })}
          action={
            <Button loading={busy} onClick={onRecheck}>
              {t("common.retry")}
            </Button>
          }
        >
          {names}
          {reasons.map((one) => (
            <div key={one}>{one}</div>
          ))}
        </Notice>
      )}
    </>
  );
}
