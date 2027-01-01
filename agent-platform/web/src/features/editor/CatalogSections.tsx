"use client";

import { Alert, Button, Checkbox, Input, Progress, Select, Space, Tag } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Rich } from "@atlas/ui";

import { t } from "@/i18n";
import { type McpSubjectInfo, useSpecLimits } from "@/api/meta";
import type { McpServerSummary, SkillListOut, SkillRefIn, ToolInfo } from "@/api/types";
import styles from "./editor.module.css";

function Section({
  id,
  title,
  desc,
  bare,
  children,
}: {
  id?: string;
  title: string;
  desc?: string;
  bare?: boolean;
  children: React.ReactNode;
}) {
  if (bare) return <>{children}</>;
  return (
    <div id={id} className={styles.section}>
      <h2 className={styles.sectionTitle}>{title}</h2>
      {desc && <p className={styles.sectionDesc}>{desc}</p>}
      {children}
    </div>
  );
}

function Usage({ label, used, limit }: { label: string; used: number; limit: number | undefined }) {
  if (limit == null) return null;
  const over = used > limit;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 10, fontSize: 12 }}>
      <span style={{ color: "var(--fg-2)", flex: "none" }}>{label}</span>
      <Progress
        style={{ flex: 1, margin: 0 }}
        percent={Math.min(100, Math.round((used / limit) * 100))}
        status={over ? "exception" : "normal"}
        showInfo={false}
        size="small"
      />
      <span style={{ fontFamily: "var(--mono)", color: over ? "var(--danger)" : "var(--fg-2)" }}>
        {used.toLocaleString("en-US")} / {limit.toLocaleString("en-US")}
      </span>
    </div>
  );
}

const NEARLY_FULL = 0.8;

function ToolsUsage({ picked, brought }: { picked: ToolInfo[]; brought: SkillBrought }) {
  const limits = useSpecLimits().data;
  const count = picked.length + brought.tools;
  const tokens = picked.reduce((n, one) => n + (one.tokens ?? 0), brought.tokens);
  if (!limits || count === 0) return null;
  return (
    <>
      <Usage
        label={brought.tools ? t("mcp.pickedWithSkills", { count: brought.tools }) : t("mcp.picked")}
        used={count}
        limit={limits.fixed_tools_max}
      />
      {tokens > limits.fixed_tokens_max * NEARLY_FULL && (
        <Usage label={t("mcp.definitionLength")} used={tokens} limit={limits.fixed_tokens_max} />
      )}
    </>
  );
}

export interface SkillBrought {
  tools: number;
  tokens: number;
}

export function broughtBy(skills: SkillRefIn[], catalog: SkillListOut | undefined): SkillBrought {
  const chosen = new Set(skills.map((s) => s.slug));
  const items = (catalog?.data ?? []).filter((s) => chosen.has(s.slug));
  return {
    tools: items.reduce((n, s) => n + s.tools, 0),
    tokens: items.reduce((n, s) => n + s.tool_tokens, 0),
  };
}

const VERSION_STATUS: Record<string, { label: string; color: string }> = {
  published: { label: t("skill.published"), color: "success" },
  disabled: { label: t("common.disabled"), color: "default" },
  revoked: { label: t("skill.unlisted"), color: "error" },
};

export function SkillsSection({
  skills,
  catalog,
  readOnly,
  onChange,
  bare,
}: {
  skills: SkillRefIn[];
  catalog: SkillListOut | undefined;
  readOnly: boolean;
  onChange: (skills: SkillRefIn[]) => void;
  bare?: boolean;
}) {
  const configured = catalog?.directory_configured ?? false;
  const bySlug = useMemo(() => new Map((catalog?.data ?? []).map((s) => [s.slug, s])), [catalog]);
  const [manual, setManual] = useState("");

  const replace = (i: number, ref: SkillRefIn) => onChange(skills.map((s, j) => (j === i ? ref : s)));

  function addManual() {
    const [slug, ver] = manual.trim().split("@");
    const version = Number(ver);
    if (!slug || !Number.isInteger(version) || version < 1) return;
    if (skills.some((k) => k.slug === slug)) return;
    onChange([...skills, { slug, version }]);
    setManual("");
  }

  const most = useSpecLimits().data?.fixed_skills_max;
  const full = most != null && skills.length >= most;

  return (
    <Section id="e-skills" title={t("common.skill")} desc={t("studio.skillsHint")} bare={bare}>
      {!configured && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("skill.noCatalog")}
          description={t("skill.noCatalogHint")}
        />
      )}

      {skills.map((ref, i) => {
        const item = bySlug.get(ref.slug);
        const current = item?.versions?.find((v) => v.version === ref.version);
        const st = current ? VERSION_STATUS[current.status] : undefined;
        const canUpgrade = item?.latest != null && ref.version != null && item.latest > ref.version;
        return (
          <div key={ref.slug} className={styles.toolRow}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <span className={styles.toolName}>{ref.slug}</span>
              {item?.has_scripts && <Tag style={{ marginLeft: 6 }}>{t("skill.hasScripts")}</Tag>}
              {Boolean(item?.tools) && <Tag style={{ marginLeft: 6 }}>{t("skill.bringsTools", { count: item!.tools })}</Tag>}
              {st && current?.status !== "published" && (
                <Tag color={st.color} style={{ marginLeft: 6 }}>
                  {st.label}
                </Tag>
              )}
              {configured && !item && (
                <Tag color="error" style={{ marginLeft: 6 }}>
                  {t("skill.notInCatalog")}
                </Tag>
              )}
              <p className={styles.toolDesc}>
                {current?.status === "revoked"
                  ? t("skill.revoked")
                  : current?.status === "disabled"
                    ? t("skill.disabled")
                    : (item?.description ?? "")}
              </p>
            </div>
            {canUpgrade && !readOnly && (
              <Button size="small" type="link" onClick={() => replace(i, { slug: ref.slug, version: item.latest })}>
                {t("skill.upgradeTo", { version: item.latest })}
              </Button>
            )}
            {configured && item ? (
              <Select
                size="small"
                style={{ width: 130 }}
                disabled={readOnly}
                value={ref.version ?? undefined}
                onChange={(version: number) => replace(i, { slug: ref.slug, version })}
                options={(item.versions ?? []).map((v) => ({
                  value: v.version,
                  label: `v${v.version} · ${VERSION_STATUS[v.status]?.label ?? v.status}`,
                  disabled: v.status !== "published" && v.version !== ref.version,
                }))}
              />
            ) : (
              <span style={{ fontFamily: "var(--mono)", fontSize: 12.5 }}>
                v{ref.version ?? "?"}
              </span>
            )}
            {!readOnly && (
              <Button size="small" type="text" danger onClick={() => onChange(skills.filter((_, j) => j !== i))}>
                {t("common.remove")}
              </Button>
            )}
          </div>
        );
      })}

      {!readOnly &&
        (configured ? (
          <Select
            style={{ width: "100%", marginTop: 8 }}
            placeholder={full ? t("skill.full", { max: most }) : t("skill.add")}
            disabled={full}
            value={null}
            showSearch
            optionFilterProp="label"
            onChange={(slug: string) => onChange([...skills, { slug, version: bySlug.get(slug)?.latest ?? null }])}
            options={(catalog?.data ?? [])
              .filter((s) => s.latest != null && !skills.some((k) => k.slug === s.slug))
              .map((s) => ({ value: s.slug, label: `${s.slug} · v${s.latest} · ${s.description ?? ""}` }))}
            notFoundContent={<Link href="/skills">{t("skill.noneToAdd")}</Link>}
          />
        ) : (
          <Space.Compact block style={{ marginTop: 8 }}>
            <Input
              value={manual}
              onChange={(e) => setManual(e.target.value)}
              onPressEnter={addManual}
              placeholder={t("skill.manualPlaceholder")}
            />
            <Button onClick={addManual}>{t("common.add")}</Button>
          </Space.Compact>
        ))}

      {skills.length > 0 && <Usage label={t("skill.picked")} used={skills.length} limit={most} />}
    </Section>
  );
}

const REVIEW_TAG: Record<string, { label: string; color: string }> = {
  invalid: { label: t("mcp.invalidDefinition"), color: "error" },
  pending_review: { label: t("mcp.pendingReview"), color: "warning" },
  rejected: { label: t("mcp.reviewRejected"), color: "error" },
};

function serverOf(t: ToolInfo): string {
  return t.server ?? t.name.split(":")[1] ?? "?";
}

const KEY_STATUS: Record<string, string> = {
  active: t("mcp.keyActive"),
  blocked: t("mcp.keyDisabled"),
  none: t("mcp.keyAfterSave"),
};

function McpSubjectBanner({ subject }: { subject: McpSubjectInfo }) {
  const keyOk = subject.key_status === "active";
  return (
    <div style={{ marginBottom: 12, fontSize: 12.5, color: "var(--fg-2)" }}>
      {!keyOk && (
        <div>
          {t("mcp.unavailable", { status: KEY_STATUS[subject.key_status] ?? subject.key_status })}
        </div>
      )}
      {subject.hidden_servers > 0 && (
        <div style={{ marginTop: 4 }}>
          {t("mcp.hiddenServers", { count: subject.hidden_servers })}
        </div>
      )}
      {subject.notes.map((n) => (
        <div key={n} style={{ marginTop: 4 }}>
          ⚠ {n}
        </div>
      ))}
    </div>
  );
}

export function McpToolsSection({
  tools,
  subject,
  servers,
  picked,
  brought,
  digests,
  policy,
  readOnly,
  onToggle,
  onPolicy,
  bare,
}: {
  bare?: boolean;
  brought: SkillBrought;
  tools: ToolInfo[];
  subject?: McpSubjectInfo | null;
  servers: McpServerSummary[];
  picked: string[];
  digests: Record<string, string>;
  policy: "warn" | "block";
  readOnly: boolean;
  onToggle: (name: string, on: boolean) => void;
  onPolicy: (policy: "warn" | "block") => void;
}) {
  const groups = useMemo(() => {
    const map = new Map<string, ToolInfo[]>();
    for (const t of tools) map.set(serverOf(t), [...(map.get(serverOf(t)) ?? []), t]);
    return [...map.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [tools]);
  const serverInfo = new Map(servers.map((s) => [s.name, s]));
  const known = new Set(tools.map((t) => t.name));
  const missing = picked.filter((n) => n.startsWith("mcp:") && !known.has(n));

  return (
    <Section id="e-mcp" title={t("studio.tools")} desc={t("studio.toolsHint")} bare={bare}>
      {subject && <McpSubjectBanner subject={subject} />}
      {groups.length === 0 && !subject && (
        <p className={styles.toolDesc}>
          <Rich>{t.rich("mcp.empty", { link: <Link href="/mcp">MCP</Link> })}</Rich>
        </p>
      )}
      {missing.length > 0 && (
        <Alert
          type={subject ? "warning" : "error"}
          showIcon
          style={{ marginBottom: 12 }}
          message={t("mcp.missingTitle")}
          description={
            subject
              ? t("mcp.missingRuntime", { tools: missing.join(t("common.listSeparator")) })
              : t("mcp.missingSave", { tools: missing.join(t("common.listSeparator")) })
          }
        />
      )}
      {groups.map(([server, list]) => {
        const info = serverInfo.get(server);
        const count = list.filter((t) => picked.includes(t.name)).length;
        return (
          <div key={server} style={{ marginBottom: 12, border: "1px solid var(--line)", borderRadius: 8 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 12px" }}>
              <b>{server}</b>
              {info?.credential_scope === "user" ? (
                <Tag color="blue">{t("mcp.userAuthorization")}</Tag>
              ) : info?.credential_scope === "subject" ? (
                <Tag>{t("mcp.viaGateway")}</Tag>
              ) : (
                <Tag>{t("mcp.platformCredential")}</Tag>
              )}
              {info?.status === "changed" && <Tag color="warning">{t("mcp.definitionChanged")}</Tag>}
              {info?.status === "stale" && <Tag color="warning">{t("mcp.refreshFailed")}</Tag>}
              <span style={{ flex: 1 }} />
              <span style={{ fontSize: 12, color: "var(--fg-2)" }}>
                {t("mcp.selectedOf", { count, total: list.length })}
              </span>
            </div>
            {list.map((one) => {
              const on = picked.includes(one.name);
              const recorded = digests[one.name];
              const drifted = on && !!recorded && !!one.digest && recorded !== one.digest;
              const review = one.review_status && one.review_status !== "ok" ? REVIEW_TAG[one.review_status] : undefined;
              return (
                <div
                  key={one.name}
                  className={`${styles.toolRow} ${one.available || on ? "" : styles.toolRowDisabled}`}
                  style={{ borderTop: "1px dashed var(--line)", padding: "8px 12px", margin: 0 }}
                >
                  <Checkbox
                    checked={on}
                    disabled={readOnly || (!one.available && !on)}
                    onChange={(e) => onToggle(one.name, e.target.checked)}
                  />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <span className={styles.toolName}>{one.model_tool_names?.[0] ?? one.name}</span>
                    {review && (
                      <Tag color={review.color} style={{ marginLeft: 6 }}>
                        {review.label}
                      </Tag>
                    )}
                    {drifted && (
                      <Tag color="warning" style={{ marginLeft: 6 }}>
                        {t("mcp.saveConfirmsDefinition")}
                      </Tag>
                    )}
                    <p className={styles.toolDesc}>{one.description}</p>
                  </div>
                </div>
              );
            })}
          </div>
        );
      })}
      <ToolsUsage picked={tools.filter((one) => picked.includes(one.name))} brought={brought} />
      {groups.length > 0 && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 10, fontSize: 12, color: "var(--fg-2)" }}>
          {t("mcp.whenChanged")}
          <Select
            size="small"
            style={{ width: 260 }}
            disabled={readOnly}
            value={policy}
            onChange={onPolicy}
            options={[
              { value: "warn", label: t("mcp.useWithNotice") },
              { value: "block", label: t("mcp.skipThisTurn") },
            ]}
          />
        </div>
      )}
    </Section>
  );
}
