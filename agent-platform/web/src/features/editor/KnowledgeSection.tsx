"use client";

import { errorText, Rich } from "@atlas/ui";
import { Alert, Button, Checkbox, Input, Modal, Radio, Skeleton, Space, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
import { type KnowledgeSetInfo, useCatalogPreview, useKnowledgeSets, useSpecLimits } from "@/api/meta";
import type { AgentSpecIn } from "@/api/types";

import styles from "./editor.module.css";

type Knowledge = NonNullable<AgentSpecIn["knowledge"]>;
type Choice = "none" | "selected" | "all_readable";

export function knowledgeSummary(k: Knowledge): string {
  if (k.scope === "all_readable") return t("knowledge.allReadable");
  return k.set_ids?.length ? t("knowledge.collections", { count: k.set_ids.length }) : t("knowledge.unused");
}

export function KnowledgeSection({
  value,
  readOnly,
  agentId,
  authSubject,
  kind,
  onChange,
}: {
  value: Knowledge;
  readOnly: boolean;
  agentId?: string;
  authSubject: "user" | "agent";
  kind: "native" | "cli";
  onChange: (v: Knowledge) => void;
}) {
  const sets = useKnowledgeSets({ agentId, authSubject });
  const subject = sets.data?.subject;
  const acting = subject ? subject.kind === "agent" : authSubject === "agent";
  const options = sets.data?.data ?? [];
  const maxSets = useSpecLimits().data?.max_knowledge_sets;
  const byId = new Map(options.map((s) => [s.id, s]));
  const ids = value.set_ids ?? [];
  const [choice, setChoice] = useState<Choice>(
    value.scope === "all_readable" ? "all_readable" : ids.length ? "selected" : "none",
  );
  const [picking, setPicking] = useState(false);
  const [preview, setPreview] = useState(false);

  function choose(next: Choice) {
    setChoice(next);
    if (next === "all_readable") onChange({ scope: "all_readable", set_ids: [] });
    else onChange({ scope: "selected", set_ids: next === "none" ? [] : ids });
  }

  const shown = choice === "all_readable" ? options : ids.map((id) => byId.get(id)).filter((s) => !!s);

  return (
    <div id="e-knowledge">
      <p className={styles.sectionDesc} style={{ marginTop: 0 }}>
        <Rich>{t.rich("knowledge.chooseHint", { a: (said) => <Link href="/knowledge">{said}</Link> })}</Rich>
      </p>
      {sets.error && <Alert type="warning" showIcon message={errorText(sets.error, t("knowledge.loadFailed"))} />}
      {subject?.notes.map((n) => (
        <div key={n} style={{ marginBottom: 6, fontSize: 12, color: "var(--fg-2)" }}>
          ⚠ {n}
        </div>
      ))}

      <Radio.Group value={choice} disabled={readOnly} onChange={(e) => choose(e.target.value as Choice)} style={{ width: "100%" }}>
        <Space direction="vertical" style={{ width: "100%" }} size={10}>
          <Radio value="none">
            <b>{t("knowledge.none")}</b>
            <div className={styles.sideHint}>{t("knowledge.noneHint")}</div>
          </Radio>
          <Radio value="selected">
            <b>{t("knowledge.selected")}</b>
            <div className={styles.sideHint}>{t("knowledge.selectedHint")}</div>
          </Radio>
          {choice === "selected" && (
            <div style={{ marginLeft: 24 }}>
              <Space direction="vertical" style={{ width: "100%" }} size={6}>
                {ids.map((id) => {
                  const s = byId.get(id);
                  return (
                    <SetCard
                      key={id}
                      id={id}
                      set={s}
                      readOnly={readOnly}
                      onRemove={() => onChange({ scope: "selected", set_ids: ids.filter((x) => x !== id) })}
                    />
                  );
                })}
                <Button size="small" disabled={readOnly || (maxSets != null && ids.length >= maxSets)} onClick={() => setPicking(true)}>
                  {t("knowledge.choose")}
                </Button>
              </Space>
            </div>
          )}
          <Radio value="all_readable" disabled={acting && choice !== "all_readable"}>
            <b>{t("knowledge.allReadable")}</b>
            <div className={styles.sideHint}>
              {acting
                ? t("knowledge.notForAgentIdentity")
                : t("knowledge.allReadableHint", { count: options.length })}
            </div>
          </Radio>
        </Space>
      </Radio.Group>

      {choice !== "none" && shown.length > 0 && (
        <Button size="small" type="link" style={{ paddingLeft: 0, marginTop: 8 }} onClick={() => setPreview(true)}>
          {t("knowledge.previewPrompt")}
        </Button>
      )}

      {picking && (
        <SetPicker
          options={options}
          initial={ids}
          max={maxSets}
          loading={sets.isPending}
          onCancel={() => setPicking(false)}
          onOk={(next) => {
            onChange({ scope: "selected", set_ids: next });
            setPicking(false);
          }}
        />
      )}
      {preview && (
        <PreviewModal sets={shown} kind={kind} dynamic={choice === "all_readable"} onClose={() => setPreview(false)} />
      )}
    </div>
  );
}

function PreviewModal({
  sets,
  kind,
  dynamic,
  onClose,
}: {
  sets: KnowledgeSetInfo[];
  kind: "native" | "cli";
  dynamic: boolean;
  onClose: () => void;
}) {
  const q = useCatalogPreview(
    sets.map((s) => ({ id: s.id, name: s.name, description: s.description, datasets: s.datasets.map((d) => d.name) })),
    kind,
  );
  return (
    <Modal open title={t("knowledge.previewTitle")} footer={null} width={680} onCancel={onClose}>
      {q.error ? (
        <Alert type="warning" showIcon message={errorText(q.error, t("knowledge.previewFailed"))} />
      ) : q.data ? (
        <pre style={{ whiteSpace: "pre-wrap", fontSize: 12.5, margin: 0 }}>{q.data.text}</pre>
      ) : (
        <Skeleton active paragraph={{ rows: 6 }} />
      )}
      <p style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 8, marginBottom: 0 }}>
        {t("knowledge.previewNote", { dynamic: dynamic ? t("knowledge.previewDynamic") : "" })}
      </p>
    </Modal>
  );
}

function SetCard({
  id,
  set,
  readOnly,
  onRemove,
}: {
  id: string;
  set: KnowledgeSetInfo | undefined;
  readOnly: boolean;
  onRemove: () => void;
}) {
  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        {set ? (
          <Link href={`/knowledge/sets/${id}`} style={{ fontWeight: 600, fontSize: 13 }}>
            {set.name}
          </Link>
        ) : (
          <b style={{ fontSize: 13 }}>🔒 {id.slice(0, 8)}…</b>
        )}
        {set && <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{t("knowledge.bases", { count: set.datasets.length })}</span>}
        <span style={{ marginLeft: "auto" }} />
        <Button size="small" type="text" danger disabled={readOnly} onClick={onRemove}>
          {t("common.remove")}
        </Button>
      </div>
      <div style={{ fontSize: 12.5, color: set && !set.description ? "var(--warning, #b7791f)" : "var(--fg-2)" }}>
        {!set
          ? t("knowledge.unusable")
          : set.description || t("knowledge.noIntro")}
      </div>
    </div>
  );
}

function SetPicker({
  options,
  initial,
  max,
  loading,
  onCancel,
  onOk,
}: {
  options: KnowledgeSetInfo[];
  initial: string[];
  max: number | undefined;
  loading: boolean;
  onCancel: () => void;
  onOk: (ids: string[]) => void;
}) {
  const [picked, setPicked] = useState<string[]>(initial);
  const [keyword, setKeyword] = useState("");
  const kw = keyword.trim().toLowerCase();
  const rows = options.filter((s) => !kw || `${s.name} ${s.description}`.toLowerCase().includes(kw));
  const toggle = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : max != null && p.length >= max ? p : [...p, id]));

  return (
    <Modal
      open
      title={t("knowledge.chooseTitle")}
      width={680}
      okText={t("knowledge.okCount", { count: picked.length })}
      cancelText={t("common.cancel")}
      onCancel={onCancel}
      onOk={() => onOk(picked)}
    >
      <Input
        allowClear
        placeholder={t("knowledge.search")}
        value={keyword}
        onChange={(e) => setKeyword(e.target.value)}
        style={{ marginBottom: 8 }}
      />
      <Space direction="vertical" style={{ width: "100%", maxHeight: 420, overflow: "auto" }} size={6}>
        {loading && <span style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{t("common.loading")}</span>}
        {!loading && rows.length === 0 && <span style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{t("knowledge.noneUsable")}</span>}
        {rows.map((s) => {
          const on = picked.includes(s.id);
          return (
            <div
              key={s.id}
              onClick={() => toggle(s.id)}
              style={{
                border: `1px solid ${on ? "var(--primary)" : "var(--border)"}`,
                borderRadius: 8,
                padding: "8px 10px",
                cursor: "pointer",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Checkbox checked={on} style={{ pointerEvents: "none" }} />
                <b style={{ fontSize: 13 }}>{s.name}</b>
                <Tag style={{ marginInlineEnd: 0 }}>{t("knowledge.bases", { count: s.datasets.length })}</Tag>
              </div>
              <div style={{ fontSize: 12.5, marginLeft: 24, color: s.description ? "var(--fg-3)" : "var(--warning, #b7791f)" }}>
                {s.description || t("knowledge.introMissing")}
              </div>
            </div>
          );
        })}
      </Space>
      <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 8 }}>
        {t("knowledge.listNote", { max: max != null ? t("knowledge.max", { max }) : "" })}
      </div>
    </Modal>
  );
}
