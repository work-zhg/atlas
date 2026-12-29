"use client";

import {
  CardGrid,
  CountFilter,
  DataTable,
  EmptyState,
  ErrorBox,
  errorText,
  Icon,
  ItemCard,
  ListToolbar,
  PageHead,
  SearchInput,
} from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, App as AntdApp, Button, Drawer, Input, Modal, Select, Skeleton, Tag, Upload } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { useSkillCatalog, useSkillReferences, useSkillUsage } from "@/api/catalog";
import {
  type SkillAction,
  useReviewSkill,
  useSkill,
  useSkMe,
  useSkillAction,
  useSkillFile,
  useSkills,
  useUploadSkill,
} from "@/api/skill-app";
import type { ManagedSkill, SkillSummary } from "@/api/skill-types";
import { PageFrame } from "@/components/PageFrame";
import { relativeTime } from "@/lib/format";
import pageStyles from "@/features/agents/agents.module.css";
import styles from "./catalog.module.css";

export const SKILL_STATUS: Record<string, { label: string; color: string }> = {
  pending_review: { label: t("nav.toReview"), color: "warning" },
  rejected: { label: t("common.rejected"), color: "default" },
  published: { label: t("skill.published"), color: "success" },
  disabled: { label: t("common.disabled"), color: "default" },
  revoked: { label: t("skill.unlisted"), color: "error" },
};

const SOURCE_LABEL: Record<string, string> = {
  builtin: t("common.builtIn"),
  tenant: t("skill.team"),
  imported: t("skill.thirdParty"),
  market: t("nav.skillMarket"),
};

const UUID = /^[0-9a-f]{8}-[0-9a-f-]{27}$/i;

export type SkillsView = "market" | "mine" | "review";

const VIEW_TITLE: Record<SkillsView, string> = { market: t("nav.skillPlaza"), mine: t("nav.myUploads"), review: t("nav.toReview") };
const VIEW_EMPTY: Record<SkillsView, string> = {
  market: t("skill.nonePublished"),
  mine: t("skill.noneUploaded"),
  review: t("skill.noneToReview"),
};

interface Row {
  skill: SkillSummary;
  latest: SkillSummary["latest"];
  pending: SkillSummary["pending"];
  references: number;
  loads7d: number;
}

export function SkillsPage({ view = "market" }: { view?: SkillsView }) {
  const skillsQ = useSkills();
  const { data: me } = useSkMe();
  const runtimeQ = useSkillCatalog();
  const [keyword, setKeyword] = useState("");
  const [source, setSource] = useState("");
  const [sort, setSort] = useState<"uses" | "updated">("uses");
  const [selected, setSelected] = useState<string>();
  const [uploading, setUploading] = useState(false);

  const rows = useMemo<Row[]>(() => {
    const runtime = new Map((runtimeQ.data?.data ?? []).map((s) => [s.slug, s]));
    return (skillsQ.data ?? []).map((skill) => ({
      skill,
      latest: skill.latest,
      pending: skill.pending,
      references: runtime.get(skill.slug)?.references ?? 0,
      loads7d: runtime.get(skill.slug)?.loads_7d ?? 0,
    }));
  }, [skillsQ.data, runtimeQ.data]);

  const visible = rows.filter((r) => {
    const kw = keyword.trim().toLowerCase();
    if (kw && ![r.skill.slug, r.latest?.description ?? r.pending?.description ?? ""].some((s) => s.toLowerCase().includes(kw))) {
      return false;
    }
    if (view === "market") return r.latest?.status === "published" && (!source || r.skill.source === source);
    if (view === "review") return !!r.pending;
    return !!r.skill.mine;
  });
  if (view === "market")
    visible.sort((a, b) =>
      sort === "uses"
        ? b.references - a.references || b.loads7d - a.loads7d
        : (b.latest?.published_at ?? "").localeCompare(a.latest?.published_at ?? ""),
    );

  return (
    <PageFrame
      head={
        <>
          <PageHead
            title={VIEW_TITLE[view]}
            extra={
              me?.can_upload && (
                <Button type="primary" icon={<Icon name="upload" size={14} />} onClick={() => setUploading(true)}>
                  {t("skill.upload")}
                </Button>
              )
            }
          />
          <ListToolbar
            extra={
              view === "market" && (
                <Select
                  style={{ width: 150 }}
                  value={sort}
                  onChange={setSort}
                  options={[
                    { value: "uses", label: t("skill.sortMostUsed") },
                    { value: "updated", label: t("agent.sortRecentlyUpdated") },
                  ]}
                />
              )
            }
          >
            <SearchInput value={keyword} onChange={setKeyword} placeholder={t("market.searchSkills")} />
            {view === "market" && (
              <CountFilter
                value={source}
                onChange={setSource}
                options={[
                  { value: "", label: t("common.all") },
                  { value: "tenant", label: t("skill.team") },
                  { value: "market", label: t("nav.skillMarket") },
                  { value: "imported", label: t("skill.thirdParty") },
                ]}
              />
            )}
          </ListToolbar>
        </>
      }
    >
      <ErrorBox error={skillsQ.error} onRetry={() => void skillsQ.refetch()} />
      {runtimeQ.error && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={t("skill.usageUnavailable")}
          description={errorText(runtimeQ.error)}
          action={
            <Button size="small" loading={runtimeQ.isFetching} onClick={() => void runtimeQ.refetch()}>
              {t("common.retry")}
            </Button>
          }
        />
      )}
      {runtimeQ.data && !runtimeQ.data.directory_configured && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={t("skill.catalogMissing")}
          description={t("skill.catalogMissingHint")}
        />
      )}
      {skillsQ.isPending && <Skeleton active paragraph={{ rows: 6 }} />}
      {skillsQ.data && visible.length === 0 && (
        <EmptyState>{keyword ? t("agent.noMatch") : VIEW_EMPTY[view]}</EmptyState>
      )}
      {view === "market" && visible.length > 0 && (
        <CardGrid>
          {visible.map((r) => (
            <ItemCard
              key={r.skill.slug}
              onOpen={() => setSelected(r.skill.slug)}
              icon={
                <span className={pageStyles.avatar} style={{ background: "#fef3c7", color: "#b45309" }}>
                  <Icon name="spark" size={18} />
                </span>
              }
              title={r.skill.slug}
              tags={r.latest?.has_scripts && <Tag>{t("skill.hasScripts")}</Tag>}
              sub={SOURCE_LABEL[r.skill.source] ?? r.skill.source}
              desc={r.latest?.description || t("common.noDescription")}
              foot={
                <>
                  <Icon name="bot" size={13} />
                  {t("skill.usedByAgents", { count: r.references })}
                </>
              }
              actions={<span style={{ fontFamily: "var(--mono)" }}>v{r.latest?.version}</span>}
            />
          ))}
        </CardGrid>
      )}
      {view !== "market" && visible.length > 0 && (
        <DataTable<Row>
          rowKey={(r) => r.skill.slug}
          dataSource={visible}
          onOpen={(r) => setSelected(r.skill.slug)}
          columns={[
            {
              title: t("common.skill"),
              render: (_, r) => (
                <div>
                  <b>{r.skill.slug}</b>{" "}
                  {(r.latest ?? r.pending)?.has_scripts && <Tag>{t("skill.hasScripts")}</Tag>}
                  <div className={styles.desc2}>
                    {(r.latest ?? r.pending)?.description ?? "—"}
                  </div>
                </div>
              ),
            },
            {
              title: t("skill.latestVersion"),
              width: 130,
              render: (_, r) => (
                <span style={{ fontFamily: "var(--mono)" }}>
                  {r.latest ? `v${r.latest.version}` : "—"}
                  {r.pending && (
                    <Tag color="warning" style={{ marginLeft: 6 }}>
                      {t("skill.newUploadPending")}
                    </Tag>
                  )}
                </span>
              ),
            },
            {
              title: t("common.status"),
              width: 90,
              render: (_, r) => {
                const st = SKILL_STATUS[(r.latest ?? r.pending)?.status ?? ""];
                return st ? <Tag color={st.color}>{st.label}</Tag> : null;
              },
            },
            {
              title: t("common.source"),
              width: 80,
              render: (_, r) => <Tag>{SOURCE_LABEL[r.skill.source] ?? r.skill.source}</Tag>,
            },
            { title: t("studio.inUse"), width: 100, render: (_, r) => t("skill.agentCount", { count: r.references }) },
            {
              title: t("skill.loads7Days"),
              width: 90,
              render: (_, r) => (
                <span style={{ color: r.loads7d === 0 && r.references > 0 ? "var(--warning)" : undefined }}>
                  {r.loads7d}
                </span>
              ),
            },
          ]}
        />
      )}
      <Drawer open={!!selected} width={520} title={null} onClose={() => setSelected(undefined)} destroyOnClose>
        {selected && <SkillDrawer key={selected} slug={selected} />}
      </Drawer>
      <UploadModal open={uploading} onClose={() => setUploading(false)} onDone={(slug) => setSelected(slug)} />
    </PageFrame>
  );
}

function SkillDrawer({ slug }: { slug: string }) {
  const skillQ = useSkill(slug);
  if (skillQ.data) return <SkillDetail skill={skillQ.data} />;
  if (skillQ.error) return <Alert type="error" showIcon message={errorText(skillQ.error)} />;
  return <Skeleton active paragraph={{ rows: 8 }} />;
}

function SkillDetail({ skill }: { skill: ManagedSkill }) {
  const { modal, message } = AntdApp.useApp();
  const ordered = [...skill.versions].sort((a, b) =>
    (b.version ?? Number.MAX_SAFE_INTEGER) - (a.version ?? Number.MAX_SAFE_INTEGER) ||
    b.created_at.localeCompare(a.created_at),
  );
  const [versionId, setVersionId] = useState<string>(
    (ordered.find((v) => v.status === "pending_review") ?? ordered.find((v) => v.version != null) ?? ordered[0])?.id ?? "",
  );
  const version = skill.versions.find((v) => v.id === versionId) ?? ordered[0];
  const [path, setPath] = useState<string>("SKILL.md");
  const fileQ = useSkillFile(version, version?.files.some((f) => f.path === path) ? path : undefined);
  const refsQ = useSkillReferences(skill.slug);
  const usageQ = useSkillUsage(7);
  const review = useReviewSkill();
  const action = useSkillAction();
  const canReview = !!useSkMe().data?.can_review;

  if (!version) return null;
  const st = SKILL_STATUS[version.status];
  const usage = (usageQ.data?.data ?? []).filter((u) => u.slug === skill.slug);
  const loads = usage.reduce((n, u) => n + u.loads, 0);
  const completed = usage.reduce((n, u) => n + u.completed_runs, 0);

  const ask = (title: string, required: boolean, onOk: (text: string) => Promise<unknown>) => {
    let text = "";
    modal.confirm({
      title,
      icon: null,
      content: (
        <Input.TextArea
          autoFocus
          rows={3}
          placeholder={required ? t("common.required") : t("skill.reasonOptional")}
          onChange={(e) => {
            text = e.target.value;
          }}
        />
      ),
      onOk: async () => {
        if (required && !text.trim()) {
          message.warning(t("skill.required"));
          throw new Error("required");
        }
        try {
          await onOk(text.trim());
        } catch (err) {
          message.error(errorText(err));
          throw err;
        }
      },
    });
  };

  const doReview = (approve: boolean) =>
    ask(approve ? t("skill.approveAndPublish") : t("skill.rejectUpload"), true, (note) =>
      review.mutateAsync({ uploadId: version.id, approve, note }).then((v) => {
        message.success(approve ? t("studio.published", { version: v.version }) : t("common.rejected"));
        setVersionId(v.id);
      }),
    );

  const doAction = (act: SkillAction, label: string, required = false) =>
    ask(label, required, (reason) =>
      action
        .mutateAsync({ slug: skill.slug, version: version.version!, action: act, reason: reason || undefined })
        .then(() => message.success(t("skill.actionDone", { label }))),
    );

  const who = (id: string) => skill.people?.[id] ?? (UUID.test(id) ? t("skill.formerEmployee") : id);
  const scan = version.scan_result as Record<string, { result?: string; hits?: string[]; by?: string; note?: string } | null>;

  return (
    <div>
      <div className={styles.detailHead}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <h2 className={styles.detailTitle}>{skill.slug}</h2>
          <div className={styles.sub}>
            {t("skill.origin", { source: SOURCE_LABEL[skill.source] ?? skill.source, createdBy: who(skill.created_by), time: relativeTime(skill.created_at) })}
          </div>
        </div>
        {st && <Tag color={st.color}>{st.label}</Tag>}
      </div>

      <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
        <Select
          size="small"
          style={{ width: 190 }}
          value={version.id}
          onChange={setVersionId}
          options={ordered.map((v) => ({
            value: v.id,
            label: `${v.version != null ? `v${v.version}` : t("common.upload")} · ${SKILL_STATUS[v.status]?.label ?? v.status}`,
          }))}
        />
        {canReview && version.status === "pending_review" && (
          <>
            <Button size="small" type="primary" onClick={() => doReview(true)}>
              {t("skill.approve")}
            </Button>
            <Button size="small" danger onClick={() => doReview(false)}>
              {t("common.reject")}
            </Button>
          </>
        )}
        {canReview && version.status === "published" && (
          <Button size="small" onClick={() => doAction("disable", t("skill.disableNote"))}>
            {t("common.disable")}
          </Button>
        )}
        {canReview && version.status === "disabled" && (
          <Button size="small" onClick={() => doAction("enable", t("skill.enableAgain"))}>
            {t("common.enable")}
          </Button>
        )}
        {canReview && (version.status === "published" || version.status === "disabled") && (
          <Button size="small" danger onClick={() => doAction("revoke", t("skill.emergencyTakedownReason"), true)}>
            {t("skill.emergencyTakedown")}
          </Button>
        )}
        {canReview && version.version != null && version.status !== "rejected" && (
          <Button size="small" type="text" onClick={() => doAction("rescan", t("skill.recheckHint"))}>
            {t("skill.recheck")}
          </Button>
        )}
      </div>

      {version.status === "revoked" && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 12 }}
          message={t("skill.takenDown")}
          description={t("skill.takenDownNote", { reason: version.status_reason ?? "" })}
        />
      )}

      <div className={styles.secTitle}>{t("common.description")}</div>
      <pre className={styles.code}>{version.description}</pre>
      <div className={styles.muted} style={{ marginTop: 4 }}>
        {t("skill.characters", { count: version.description.length })}
      </div>

      <div className={styles.secTitle}>
        {t("skill.filesSummary", { count: version.file_count, size: (version.size_bytes / 1024).toFixed(1) })}
      </div>
      {version.files.map((f) => (
        <button
          key={f.path}
          type="button"
          className={styles.fileRow}
          aria-pressed={f.path === path}
          onClick={() => setPath(f.path)}
        >
          <Icon name="file" size={13} />
          <span style={{ flex: 1 }}>{f.path}</span>
          {f.executable && <Tag color="warning">{t("skill.executable")}</Tag>}
          <span className={styles.muted}>{f.size} B</span>
        </button>
      ))}
      <div style={{ marginTop: 8 }}>
        {version.status === "rejected" ? (
          <span className={styles.muted}>{t("skill.rejectedDeleted")}</span>
        ) : fileQ.isPending && fileQ.fetchStatus !== "idle" ? (
          <Skeleton active paragraph={{ rows: 3 }} />
        ) : fileQ.error ? (
          <span className={styles.muted}>{errorText(fileQ.error)}</span>
        ) : fileQ.data !== undefined ? (
          <pre className={styles.code}>{fileQ.data}</pre>
        ) : null}
      </div>
      <div className={styles.muted} style={{ marginTop: 4, fontFamily: "var(--mono)", wordBreak: "break-all" }}>
        {version.content_hash}
      </div>

      <div className={styles.secTitle}>
        <Icon name="shield" size={13} />
        {t("skill.safetyCheck")}
      </div>
      {(
        [
          ["archive", t("skill.checkArchive")],
          ["structure", t("skill.checkStructure")],
          ["content", t("skill.checkSensitive")],
          ["similarity", t("skill.checkConflict")],
          ["review", t("skill.checkHuman")],
        ] as const
      ).map(([key, label]) => {
        const layer = scan[key];
        const result = layer?.result ?? (key === "review" ? "pending" : "pass");
        const color = result === "pass" || result === "adopted" ? "success" : result === "warn" ? "warning" : result === "reject" ? "error" : "default";
        return (
          <div key={key} className={styles.scan}>
            <Tag color={color} style={{ minWidth: 56, textAlign: "center" }}>
              {{ pass: t("skill.passed"), warn: t("skill.notice"), reject: t("common.reject"), skipped: t("skill.reviewExempt"), adopted: t("skill.registered"), pending: t("skill.pending") }[result] ?? result}
            </Tag>
            <div style={{ flex: 1 }}>
              <b>{label}</b>
              {key === "review" && layer?.by && (
                <span className={styles.muted}>
                  {" "}
                  · {who(layer.by)}
                  {layer.note ? ` · ${layer.note}` : ""}
                </span>
              )}
              {!!layer?.hits?.length && (
                <ul className={styles.hits}>
                  {layer.hits.slice(0, 20).map((h) => (
                    <li key={h}>{h}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        );
      })}

      <div className={styles.secTitle}>{t("service.agentsUsing")}</div>
      {refsQ.data?.data.length ? (
        refsQ.data.data.map((r) => (
          <div key={`${r.agent_id}-${r.subagent ?? ""}`} className={styles.kv}>
            <span>
              <Link href={`/agents/${r.agent_id}`}>{r.agent_name}</Link> v{r.agent_version}
              {r.subagent && ` → ${r.subagent}`}
            </span>
            <span>
              {t("skill.versionChats", { version: r.skill_version, count: r.active_threads })}
            </span>
          </div>
        ))
      ) : (
        <div className={styles.muted}>{refsQ.isPending ? t("common.loading") : t("service.noAgentReferences")}</div>
      )}

      <div className={styles.secTitle}>{t("skill.effect7Days")}</div>
      <div className={styles.kv}>
        <span>{t("skill.runsLoaded")}</span>
        <span>{loads}</span>
      </div>
      <div className={styles.kv}>
        <span>{t("skill.runsCompleted")}</span>
        <span>
          {completed}
          {loads > 0 && t("skill.percent", { percent: Math.round((completed / loads) * 100) })}
        </span>
      </div>
    </div>
  );
}

function UploadModal({
  open,
  onClose,
  onDone,
}: {
  open: boolean;
  onClose: () => void;
  onDone: (slug: string) => void;
}) {
  const { message } = AntdApp.useApp();
  const upload = useUploadSkill();
  const [file, setFile] = useState<File>();
  const [source, setSource] = useState("tenant");
  const [origin, setOrigin] = useState("");
  const err = upload.error as ApiError | null;
  const hits = (err?.details?.hits as string[] | undefined) ?? [];

  const close = () => {
    upload.reset();
    setFile(undefined);
    onClose();
  };

  return (
    <Modal
      title={t("skill.upload")}
      open={open}
      onCancel={close}
      okText={t("common.upload")}
      okButtonProps={{ disabled: !file || (source === "imported" && !origin), loading: upload.isPending }}
      onOk={() =>
        file &&
        upload.mutate(
          { file, source, originUrl: origin || undefined },
          {
            onSuccess: (v) => {
              message.success(
                v.status === "published" ? t("skill.publishedVersion", { slug: v.slug, version: v.version }) : t("skill.uploadedPending", { slug: v.slug }),
              );
              onDone(v.slug);
              close();
            },
          },
        )
      }
    >
      <Upload.Dragger
        accept=".zip"
        maxCount={1}
        beforeUpload={(f) => {
          setFile(f);
          upload.reset();
          return false;
        }}
        onRemove={() => setFile(undefined)}
        fileList={file ? [{ uid: "1", name: file.name, status: "done" }] : []}
      >
        <p style={{ margin: "8px 0" }}>{t("skill.dropPackage")}</p>
        <p className={styles.muted}>{t("skill.packageRules")}</p>
      </Upload.Dragger>
      <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
        <Select
          value={source}
          onChange={setSource}
          style={{ width: 200 }}
          options={[
            { value: "tenant", label: t("skill.team") },
            { value: "imported", label: t("skill.thirdParty") },
          ]}
        />
        {source === "imported" && (
          <Input value={origin} onChange={(e) => setOrigin(e.target.value)} placeholder={t("skill.sourceUrl")} />
        )}
      </div>
      {err && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 12 }}
          message={err.code === "SCAN_BLOCKED" ? t("skill.checkFailed") : t("skill.uploadFailed")}
          description={
            hits.length ? (
              <ul className={styles.hits}>
                {hits.map((h) => (
                  <li key={h}>{h}</li>
                ))}
              </ul>
            ) : (
              errorText(err)
            )
          }
        />
      )}
    </Modal>
  );
}
