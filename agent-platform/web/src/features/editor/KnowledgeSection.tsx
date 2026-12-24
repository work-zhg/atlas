"use client";

/**
 * 编辑器里的「知识」：选这个智能体能查哪些知识集（doc/design/knowledge-set-design.html）。
 *
 * 三选一：不使用 / 指定知识集 / 使用者能读的全部知识集。不能单独选知识库。
 * 知识集归知识库：名称、介绍、里面的库、每次带回几段都由知识集的维护人定，这里只选。
 * 知识集的名称和介绍会追加进提示词里的「可查的知识」，模型据此判断什么时候查、查哪个。
 *
 * ★ 选了不是授权：运行时知识库按这一轮的权限主体（X-Auth-Uid）判 —— 以人为权限是使用者本人，
 *   以 Agent 为权限是它的数字员工。用不了的知识集不列出、跳过并提示（同 MCP）。
 * ★ 能选的知识集 = 权限主体能用的（Atlas /v1/knowledge-sets）；保存时服务端再校验一次新选的。
 */
import { errorText } from "@atlas/ui";
import { Alert, Button, Checkbox, Input, Modal, Radio, Skeleton, Space, Tag } from "antd";
import Link from "next/link";
import { useState } from "react";

import { type KnowledgeSetInfo, useCatalogPreview, useKnowledgeSets, useSpecLimits } from "@/api/meta";
import type { AgentSpecIn } from "@/api/types";

import styles from "./editor.module.css";

type Knowledge = NonNullable<AgentSpecIn["knowledge"]>;
type Choice = "none" | "selected" | "all_readable";

export function knowledgeSummary(k: Knowledge): string {
  if (k.scope === "all_readable") return "使用者能读的全部知识集";
  return k.set_ids?.length ? `${k.set_ids.length} 个知识集` : "不使用";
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
  /** 编辑已有的 Agent：按它的权限主体列知识集；新建时按 authSubject */
  agentId?: string;
  authSubject: "user" | "agent";
  /** CLI 智能体看到的工具名和原生的不一样：预览要按它生成 */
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
        选这个智能体能查哪些知识集。每个知识集的介绍由它的维护人在 <Link href="/knowledge">知识集</Link>{" "}
        里写，模型据此判断什么时候查。
      </p>
      {sets.error && <Alert type="warning" showIcon message={errorText(sets.error, "读取知识集失败：")} />}
      {subject?.notes.map((n) => (
        <div key={n} style={{ marginBottom: 6, fontSize: 12, color: "var(--fg-2)" }}>
          ⚠ {n}
        </div>
      ))}

      <Radio.Group value={choice} disabled={readOnly} onChange={(e) => choose(e.target.value as Choice)} style={{ width: "100%" }}>
        <Space direction="vertical" style={{ width: "100%" }} size={10}>
          <Radio value="none">
            <b>不使用知识库</b>
            <div className={styles.sideHint}>这个智能体不查知识库</div>
          </Radio>
          <Radio value="selected">
            <b>指定知识集</b>
            <div className={styles.sideHint}>只能查选中的知识集；每个人仍然只查到自己有权限的知识库</div>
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
                  + 选择知识集
                </Button>
              </Space>
            </div>
          )}
          <Radio value="all_readable" disabled={acting && choice !== "all_readable"}>
            <b>使用者能读的全部知识集</b>
            <div className={styles.sideHint}>
              {acting
                ? "以智能体为权限时不可用"
                : `每个人能用的知识集不同；以后新建的知识集也自动可用（你现在能用 ${options.length} 个）`}
            </div>
          </Radio>
        </Space>
      </Radio.Group>

      {choice !== "none" && shown.length > 0 && (
        <Button size="small" type="link" style={{ paddingLeft: 0, marginTop: 8 }} onClick={() => setPreview(true)}>
          预览提示词里追加的「可查的知识」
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
    <Modal open title="平台会在提示词末尾追加这一节" footer={null} width={680} onCancel={onClose}>
      {q.error ? (
        <Alert type="warning" showIcon message={errorText(q.error, "生成预览失败：")} />
      ) : q.data ? (
        <pre style={{ whiteSpace: "pre-wrap", fontSize: 12.5, margin: 0 }}>{q.data.text}</pre>
      ) : (
        <Skeleton active paragraph={{ rows: 6 }} />
      )}
      <p style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 8, marginBottom: 0 }}>
        {dynamic && "这里按你现在的权限展示，每个人看到的不一样。"}
        每一轮按使用者的权限确定：一个库都读不到的知识集不会出现。介绍由各知识集的维护人写。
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
        {set && <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{set.datasets.length} 个知识库</span>}
        <span style={{ marginLeft: "auto" }} />
        <Button size="small" type="text" danger disabled={readOnly} onClick={onRemove}>
          移除
        </Button>
      </div>
      <div style={{ fontSize: 12.5, color: set && !set.description ? "var(--warning, #b7791f)" : "var(--fg-2)" }}>
        {!set
          ? "用不了：知识集已删除，或里面没有能读的知识库（运行时跳过并提示）"
          : set.description || "维护人还没写介绍：智能体只能看到库名"}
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
  /** 最多选几个；还没取到上限时不拦，保存时服务端会核对 */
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
      title="选择知识集"
      width={680}
      okText={`确定（${picked.length}）`}
      cancelText="取消"
      onCancel={onCancel}
      onOk={() => onOk(picked)}
    >
      <Input
        allowClear
        placeholder="搜索知识集"
        value={keyword}
        onChange={(e) => setKeyword(e.target.value)}
        style={{ marginBottom: 8 }}
      />
      <Space direction="vertical" style={{ width: "100%", maxHeight: 420, overflow: "auto" }} size={6}>
        {loading && <span style={{ fontSize: 12.5, color: "var(--fg-3)" }}>加载中…</span>}
        {!loading && rows.length === 0 && <span style={{ fontSize: 12.5, color: "var(--fg-3)" }}>没有能用的知识集</span>}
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
                <Tag style={{ marginInlineEnd: 0 }}>{s.datasets.length} 个知识库</Tag>
              </div>
              <div style={{ fontSize: 12.5, marginLeft: 24, color: s.description ? "var(--fg-3)" : "var(--warning, #b7791f)" }}>
                {s.description || "还没写介绍"}
              </div>
            </div>
          );
        })}
      </Space>
      <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 8 }}>
        列出的是能用的知识集（其中至少有一个公有的库，或有数据权限的私有库）。{max != null && `最多选 ${max} 个；`}不能单独选知识库。
      </div>
    </Modal>
  );
}
