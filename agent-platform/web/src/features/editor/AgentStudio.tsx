"use client";

import { ErrorBox, errorText, Icon, type IconName, LoadMore, Rich } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App as AntdApp,
  Button,
  Checkbox,
  Drawer,
  Dropdown,
  Input,
  InputNumber,
  Modal,
  Segmented,
  Select,
  Skeleton,
  Space,
  Switch,
  Tag,
  Tooltip,
} from "antd";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { t } from "@/i18n";
import {
  agentDraftApi,
  useAgent,
  useAgents,
  useAgentVersionDetail,
  useAgentVersions,
  useCreateAgent,
  useDefaultAgent,
  useSetAgentStatus,
  useSetAuthSubject,
  useSetDefaultAgent,
  useUpdateAgent,
} from "@/api/agents";
import { useAgentBots } from "@/api/bots";
import { useMcpServers, useSkillCatalog } from "@/api/catalog";
import { qk } from "@/api/keys";
import { useModels, useSpecLimits, useTools } from "@/api/meta";
import type { AgentDetail, AuthSubject, ModelInfo } from "@/api/types";
import { AVATAR_KEYS, avatarBackground, avatarLetter } from "@/features/agents/avatar";
import { newSlug } from "@/features/agents/templates";
import { relativeTime } from "@/lib/format";
import { http } from "@/lib/http";
import { CredentialSummaryLine } from "@/features/credentials/CredentialSummaryLine";
import { can, useMe } from "@/lib/session";
import { useSendMessage } from "@atlas/chat-ui/src/api/runs";
import { Composer } from "@atlas/chat-ui/src/chat/Composer";
import { APPROVAL_MODES, CLI_MODES } from "@atlas/chat-ui/src/lib/labels";
import { ThreadConversation } from "@atlas/chat-ui/src/chat/ThreadConversation";
import type { ApprovalMode } from "@atlas/chat-ui/src/lib/events";
import { newIdempotencyKey } from "@atlas/chat-ui/src/lib/id";
import { ApiError } from "@atlas/web-core";

import { IdentityPanel, SharingPanel } from "./AccessSections";
import { BotsSection } from "./BotsSection";
import { broughtBy, McpToolsSection, SkillsSection } from "./CatalogSections";
import { KnowledgeSection, knowledgeSummary } from "./KnowledgeSection";
import { mergeSpec } from "./merge";
import { ModelParamsForm } from "./ModelParamsForm";
import { Choice, Group } from "./parts";
import { CHART_TOOL, reconcileModelSpec, type ResolvedSpec } from "./spec-defaults";
import styles from "./studio.module.css";
import { coEditorsText, useCoEditors } from "./useCoEditors";

const SUBAGENT_TOOL = "task";
const SAVE_DELAY_MS = 800;

function BrowserCap({
  on,
  disabled,
  hint,
  onChange,
}: {
  on: boolean;
  disabled: boolean;
  hint?: string;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className={styles.cap}>
      <span className={styles.capIcon}>
        <Icon name="globe" size={16} />
      </span>
      <div className={styles.capText}>
        <b>{t("device.browser")}</b>
        <div>{hint ?? t("studio.browserHint")}</div>
      </div>
      <Switch checked={on} disabled={disabled} onChange={onChange} />
    </div>
  );
}

function VisionCap({
  on,
  vision,
  disabled,
  onChange,
}: {
  on: boolean;
  vision: boolean | undefined;
  disabled: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className={styles.cap}>
      <span className={styles.capIcon}>
        <Icon name="eye" size={16} />
      </span>
      <div className={styles.capText}>
        <b>{t("studio.vision")}</b>
        <div>
          {vision === false
            ? t("studio.visionUnsupported")
            : t("studio.visionHint")}
        </div>
      </div>
      <Switch checked={on && vision !== false} disabled={disabled || vision === false} onChange={onChange} />
    </div>
  );
}

function AutoSelectCap({
  on,
  ownIdentity,
  disabled,
  onChange,
}: {
  on: boolean;
  ownIdentity: boolean;
  disabled: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className={styles.cap}>
      <span className={styles.capIcon}>
        <Icon name="spark" size={16} />
      </span>
      <div className={styles.capText}>
        <b>{t("studio.autoSelect")}</b>
        <div>{ownIdentity ? t("studio.autoSelectOwnHint") : t("studio.autoSelectHint")}</div>
      </div>
      <Switch checked={on} disabled={disabled} onChange={onChange} aria-label={t("studio.autoSelect")} />
    </div>
  );
}

function ChartCap({
  on,
  onDevice,
  disabled,
  onChange,
}: {
  on: boolean;
  onDevice: boolean;
  disabled: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className={styles.cap}>
      <span className={styles.capIcon}>
        <Icon name="chart" size={16} />
      </span>
      <div className={styles.capText}>
        <b>{t("studio.charts")}</b>
        <div>
          {onDevice
            ? t("studio.chartsLocalHint")
            : t("studio.chartsHint")}
        </div>
      </div>
      <Switch checked={on} disabled={disabled} onChange={onChange} />
    </div>
  );
}

function withTask(spec: ResolvedSpec): ResolvedSpec {
  const has = spec.tool_names.includes(SUBAGENT_TOOL);
  if (spec.subagents.length > 0 && !has) return { ...spec, tool_names: [...spec.tool_names, SUBAGENT_TOOL] };
  if (spec.subagents.length === 0 && has) return { ...spec, tool_names: spec.tool_names.filter((n) => n !== SUBAGENT_TOOL) };
  return spec;
}

function modelLabel(m: ModelInfo): string {
  return m.display_name || m.model;
}

function BasicInfoModal({ detail, onClose }: { detail: AgentDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const update = useUpdateAgent(detail.id);
  const [name, setName] = useState(detail.name);
  const [description, setDescription] = useState(detail.description);
  const [avatar, setAvatar] = useState(detail.avatar_key);
  return (
    <Modal
      open
      title={t("common.basicInfo")}
      okText={t("common.save")}
      cancelText={t("common.cancel")}
      confirmLoading={update.isPending}
      okButtonProps={{ disabled: !name.trim() }}
      onCancel={onClose}
      onOk={() =>
        update.mutate(
          { name: name.trim(), description, avatar_key: avatar },
          { onSuccess: onClose, onError: (e) => message.error(errorText(e)) },
        )
      }
    >
      <span className={styles.label}>{t("studio.avatar")}</span>
      <div className={styles.row} style={{ marginBottom: 16 }}>
        {AVATAR_KEYS.map((k) => (
          <button
            key={k}
            type="button"
            aria-label={t("studio.avatarOf", { number: k })}
            aria-pressed={avatar === k}
            onClick={() => setAvatar(k)}
            className={styles.avatar}
            style={{
              background: avatarBackground(k),
              outline: avatar === k ? "2px solid var(--primary)" : "none",
              outlineOffset: 2,
            }}
          >
            {avatarLetter(name || t("studio.avatarLetter"))}
          </button>
        ))}
      </div>
      <span className={styles.label}>{t("common.name")}</span>
      <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} style={{ marginBottom: 16 }} />
      <span className={styles.label}>{t("common.description")}</span>
      <Input.TextArea
        rows={3}
        value={description}
        onChange={(e) => setDescription(e.target.value)}
        placeholder={t("studio.descriptionPlaceholder")}
      />
      <p className={styles.hint} style={{ marginTop: 6 }}>
        {t("studio.descriptionHint")}
      </p>
    </Modal>
  );
}

function VersionsDrawer({
  detail,
  hasDraft,
  onClose,
  onRestore,
}: {
  detail: AgentDetail;
  hasDraft: boolean;
  onClose: () => void;
  onRestore: (spec: unknown, version: number) => void;
}) {
  const { message } = AntdApp.useApp();
  const versionsQ = useAgentVersions(detail.id);
  const versions = versionsQ.data?.pages.flatMap((p) => p.data) ?? [];
  const pick = useAgentVersionDetail(detail.id);
  const restore = (version: number) =>
    pick.mutate(version, {
      onSuccess: (v) => onRestore(v.spec, v.version),
      onError: (e) => message.error(errorText(e)),
    });
  return (
    <Drawer open onClose={onClose} title={t("studio.versions")} width={460}>
      {versionsQ.isPending && <Skeleton active />}
      {versionsQ.error && <Alert type="error" showIcon message={errorText(versionsQ.error)} />}
      {hasDraft && (
        <div className={styles.version}>
          <b style={{ width: 52 }}>{t("common.draft")}</b>
          <div style={{ flex: 1 }}>
            <div>{t("studio.unpublished")}</div>
            <div className={styles.saveState}>{detail.draft_updated_at ? relativeTime(detail.draft_updated_at) : ""}</div>
          </div>
          <Tag color="warning">{t("studio.notPublished")}</Tag>
        </div>
      )}
      {versions.map((v) => (
        <div key={v.id} className={styles.version}>
          <b style={{ width: 52 }}>v{v.version}</b>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div>{v.note || (v.version === 1 ? t("studio.firstSave") : t("memory.noNotes"))}</div>
            <div className={styles.saveState}>{relativeTime(v.created_at)}</div>
          </div>
          {v.version === detail.version ? (
            <Tag color="success">{t("studio.inUse")}</Tag>
          ) : (
            <Button
              size="small"
              loading={pick.isPending && pick.variables === v.version}
              disabled={pick.isPending}
              onClick={() => restore(v.version)}
            >
              {t("memoryOp.restore")}
            </Button>
          )}
        </div>
      ))}
      <LoadMore query={versionsQ} />
    </Drawer>
  );
}

function PublishModal({
  onClose,
  onPublish,
  busy,
  firstTime,
}: {
  onClose: () => void;
  onPublish: (note: string) => void;
  busy: boolean;
  firstTime: boolean;
}) {
  const [note, setNote] = useState("");
  return (
    <Modal
      open
      title={firstTime ? t("studio.publishAgent") : t("studio.publishVersion")}
      okText={t("common.publish")}
      cancelText={t("common.cancel")}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => onPublish(note.trim())}
    >
      <span className={styles.label}>{t("studio.whatChanged")}</span>
      <Input.TextArea
        rows={3}
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder={t("studio.whatChangedExample")}
        maxLength={500}
      />
      <p className={styles.hint} style={{ marginTop: 8 }}>
        {firstTime
          ? t("studio.publishHint")
          : t("studio.publishVersionHint")}
      </p>
    </Modal>
  );
}

function Preview({
  agentId,
  flush,
  name,
  onDevice,
}: {
  agentId: string;
  flush: () => Promise<void>;
  name: string;
  onDevice: boolean;
}) {
  const { message } = AntdApp.useApp();
  const sendMessage = useSendMessage();
  const [threadId, setThreadId] = useState<string | null>(null);
  const [fill, setFill] = useState<{ text: string; seq: number }>();

  const start = async (text: string) => {
    try {
      await flush();
      const thread = await agentDraftApi.previewThread(agentId);
      await sendMessage.mutateAsync({
        threadId: thread.id,
        content: [{ type: "text", text }],
        idempotencyKey: newIdempotencyKey(),
      });
      setThreadId(thread.id);
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  };

  return (
    <aside className={styles.preview} aria-label={t("studio.testPreview")}>
      <div className={styles.previewHead}>
        <b>{t("studio.testPreview")}</b>
        <Tag style={{ marginInlineEnd: 0 }}>{t("studio.usesChanges")}</Tag>
        <span style={{ flex: 1 }} />
        <Button
          size="small"
          type="text"
          icon={<Icon name="refresh" size={14} />}
          disabled={!threadId}
          onClick={() => setThreadId(null)}
          title={t("studio.clearChat")}
        />
      </div>
      <div className={styles.previewBody}>
        {threadId ? (
          <ThreadConversation
            key={threadId}
            threadId={threadId}
            hideHeader
            beforeSend={flush}
            placeholder={t("studio.tryMessage")}
          />
        ) : (
          <>
            <div className={styles.previewEmpty}>
              <Icon name="chat" size={28} style={{ color: "var(--primary)" }} />
              <b style={{ color: "var(--fg)", marginTop: 10 }}>{t("studio.tryWith", { name })}</b>
              <div style={{ fontSize: 13, marginTop: 4 }}>{t("studio.immediate")}</div>
              {onDevice && (
                <div style={{ fontSize: 12.5, marginTop: 6, color: "var(--fg-3)", maxWidth: 320 }}>
                  {t("studio.testOnDevice")}
                </div>
              )}
              <div className={styles.chips}>
                {[t("studio.askAbility"), t("studio.askReport"), t("studio.askSummary")].map((q) => (
                  <button
                    key={q}
                    type="button"
                    className={styles.chip}
                    onClick={() => setFill({ text: q, seq: (fill?.seq ?? 0) + 1 })}
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
            <div className={styles.previewFoot}>
              <Composer bare running={false} placeholder={t("studio.tryMessage")} fill={fill} onSend={(t) => start(t)} />
            </div>
          </>
        )}
      </div>
    </aside>
  );
}

type SaveState = "idle" | "saving" | "saved" | "error";

export function AgentStudio({ agentId }: { agentId: string }) {
  const router = useRouter();
  const qc = useQueryClient();
  const { message, modal } = AntdApp.useApp();
  const { data: me } = useMe();
  const detailQ = useAgent(agentId);
  const detail = detailQ.data;
  const modelsQ = useModels({ agentId });
  const specLimits = useSpecLimits().data;
  const toolsQ = useTools({ agentId, authSubject: detail?.auth_subject ?? "user" });
  const skillCatalogQ = useSkillCatalog();
  const mcpServersQ = useMcpServers();
  const candidatesQ = useAgents({ status: "enabled" });
  const defaultQ = useDefaultAgent();
  const botsQ = useAgentBots(agentId);
  const setDefault = useSetDefaultAgent();
  const setStatus = useSetAgentStatus(agentId);
  const setSubject = useSetAuthSubject(agentId);
  const createAgent = useCreateAgent();
  const coEditors = useCoEditors(
    agentId,
    !!detail && (detail.my_level === "OWNER" || (detail.my_level === "WRITE" && detail.auth_subject === "user")),
  );

  const [spec, setSpecState] = useState<ResolvedSpec | null>(null);
  const specRef = useRef<ResolvedSpec | null>(null);
  const [hasDraft, setHasDraft] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState<unknown>();
  const [publishError, setPublishError] = useState<ApiError | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({
    env: true,
    prompt: true,
    model: true,
    caps: true,
    knowledge: true,
    skills: false,
    tools: false,
    collab: false,
    questions: false,
    completion: false,
    bots: false,
    advanced: false,
  });
  const [showParams, setShowParams] = useState(false);
  const [dialog, setDialog] = useState<"basic" | "share" | "versions" | "publish" | null>(null);

  const revRef = useRef(0);
  const baseRef = useRef<ResolvedSpec | null>(null);
  const load = useCallback((d: AgentDetail) => {
    const s = (d.draft_spec ?? d.spec) as unknown as ResolvedSpec;
    specRef.current = s;
    baseRef.current = s;
    setSpecState(s);
    setHasDraft(d.has_draft ?? false);
    revRef.current = d.draft_rev ?? 0;
  }, []);

  const loadedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!detail || loadedFor.current === detail.id) return;
    loadedFor.current = detail.id;
    load(detail);
  }, [detail, load]);

  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pending = useRef<ResolvedSpec | null>(null);
  const resolving = useRef(false);
  const refetchDetail = detailQ.refetch;
  const saveNow = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const s = pending.current;
    if (!s) return;
    pending.current = null;
    setSaveState("saving");
    try {
      revRef.current = (await agentDraftApi.save(agentId, s, revRef.current)).rev;
      baseRef.current = s;
      setSaveState("saved");
      setSaveError(undefined);
      setHasDraft(true);
    } catch (e) {
      setSaveState("error");
      setSaveError(e);
      throw e;
    }
  }, [agentId]);
  const flush = useCallback(async () => {
    if (pending.current) await saveNow();
  }, [saveNow]);
  useEffect(() => () => void flush().catch(() => undefined), [flush]);

  const setSpec = (next: ResolvedSpec | ((s: ResolvedSpec) => ResolvedSpec)) => {
    const prev = specRef.current;
    if (!prev) return;
    const value = withTask(typeof next === "function" ? next(prev) : next);
    specRef.current = value;
    setSpecState(value);
    pending.current = value;
    if (timer.current) clearTimeout(timer.current);
    if (!resolving.current) timer.current = setTimeout(() => void saveNow().catch(onConflict), SAVE_DELAY_MS);
    setSaveState("saving");
  };
  function onConflict(e: unknown): boolean {
    if (!(e instanceof ApiError) || e.code !== "DRAFT_CONFLICT") return false;
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (!resolving.current) {
      resolving.current = true;
      void settleConflict(errorText(e));
    }
    return true;
  }
  async function settleConflict(why: ReactNode) {
    const { data, error } = await refetchDetail();
    if (!data || error) {
      resolving.current = false;
      pending.current = specRef.current;
      setSaveState("error");
      setSaveError(error);
      return;
    }
    const takeLatest = () => {
      resolving.current = false;
      pending.current = null;
      load(data);
      setSaveState("idle");
      setSaveError(undefined);
    };
    const mine = specRef.current;
    const base = baseRef.current;
    const merged = mine && base && mergeSpec(base, mine, (data.draft_spec ?? data.spec) as unknown as ResolvedSpec);
    if (!merged || !merged.mine.length) {
      modal.warning({ title: t("studio.changedByOthers"), content: why, okText: t("studio.loadLatest"), keyboard: false, onOk: takeLatest });
      return;
    }
    modal.confirm({
      title: t("studio.changedByOthers"),
      width: 520,
      keyboard: false,
      content: (
        <>
          <p>{t("studio.unsavedMine", { fields: merged.mine.join(t("common.listSeparator")) })}</p>
          <p>
            {merged.clashes.length
              ? t("studio.clashes", { fields: merged.clashes.join(t("common.listSeparator")) })
              : t("studio.noClash")}
          </p>
        </>
      ),
      okText: t("studio.keepMine"),
      cancelText: t("studio.discardMine"),
      onOk: () => {
        takeLatest();
        setSpec(merged.spec);
      },
      onCancel: takeLatest,
    });
  }
  const patch = (p: Partial<ResolvedSpec>) => setSpec((s) => ({ ...s, ...p }));
  const patchModel = (p: Partial<ResolvedSpec["model"]>) => setSpec((s) => ({ ...s, model: { ...s.model, ...p } }));
  const patchLimits = (p: Partial<ResolvedSpec["limits"]>) => setSpec((s) => ({ ...s, limits: { ...s.limits, ...p } }));

  const models = modelsQ.data?.data ?? [];
  const modelInfo = useMemo(() => models.find((m) => m.model === spec?.model.model), [models, spec?.model.model]);

  if (detailQ.isLoadingError) {
    const hidden = detailQ.error instanceof ApiError && detailQ.error.status < 500;
    return (
      <div className={styles.studio} style={{ padding: 32 }}>
        {hidden ? (
          <Alert type="error" showIcon message={t("studio.notFound")} />
        ) : (
          <ErrorBox error={detailQ.error} onRetry={() => void detailQ.refetch()} />
        )}
      </div>
    );
  }
  if (!detail || !spec) {
    return (
      <div className={styles.studio} style={{ padding: 32 }}>
        <Skeleton active paragraph={{ rows: 10 }} />
      </div>
    );
  }
  const isOwner = detail.my_level === "OWNER";
  const canEdit = isOwner || (detail.my_level === "WRITE" && detail.auth_subject === "user");
  const readOnly = !canEdit;
  const cli = spec.kind === "cli";
  const onDevice = cli && spec.cli?.placement === "device";
  const localLogin = onDevice && spec.cli?.model_source === "local_login";
  const isDefault = defaultQ.data?.id === detail.id;

  const toggle = (k: string) => setOpen((o) => ({ ...o, [k]: !o[k] }));

  const publish = async (note: string) => {
    setPublishing(true);
    setPublishError(null);
    try {
      await flush();
      const out = await agentDraftApi.publish(agentId, note, revRef.current);
      qc.setQueryData(qk.agents.detail(agentId), out);
      void qc.invalidateQueries({ queryKey: qk.agents.all });
      revRef.current = out.draft_rev ?? 0;
      setHasDraft(false);
      setDialog(null);
      message.success(t("studio.published", { version: out.version }));
    } catch (e) {
      if (!onConflict(e)) setPublishError(e as ApiError);
      setDialog(null);
    } finally {
      setPublishing(false);
    }
  };

  const discard = () =>
    modal.confirm({
      title: t("studio.confirmDiscard"),
      content: t("studio.discardWarning"),
      okText: t("studio.discard"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: async () => {
        if (timer.current) clearTimeout(timer.current);
        pending.current = null;
        try {
          await agentDraftApi.discard(agentId, revRef.current);
        } catch (e) {
          if (onConflict(e)) return;
          throw e;
        }
        const { data } = await refetchDetail();
        if (data) load(data);
        setSaveState("idle");
      },
    });

  const duplicate = () =>
    createAgent.mutate(
      {
        slug: newSlug("agent"),
        name: t("agent.copyName", { name: detail.name }),
        description: detail.description,
        avatar_key: detail.avatar_key,
        spec,
        auth_subject: "user",
      },
      {
        onSuccess: (a) => {
          message.success(t("agent.duplicated"));
          router.push(`/agents/${a.id}`);
        },
        onError: (e) => message.error(errorText(e)),
      },
    );

  const archive = () =>
    modal.confirm({
      title: t("common.confirmArchive", { name: detail.name }),
      content: t("agent.archiveHint"),
      okText: t("common.archive"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: () =>
        setStatus.mutateAsync("archived").then(() => {
          message.success(t("agent.archived"));
          router.push("/agents");
        }),
    });

  const switchIdentity = (next: AuthSubject) => {
    if (next === detail.auth_subject) return;
    modal.confirm({
      title: next === "agent" ? t("studio.confirmAsAgent") : t("studio.confirmAsUser"),
      content:
        next === "agent"
          ? t("studio.asAgentNote")
          : t("studio.asUserNote"),
      okText: t("common.ok"),
      cancelText: t("common.cancel"),
      onOk: () =>
        setSubject.mutateAsync(next).then(
          () => message.success(t("studio.changed")),
          (e: Error) => {
            message.error(errorText(e));
          },
        ),
    });
  };

  const capsList = (toolsQ.data?.data ?? []).filter((t) => t.kind !== "mcp" && t.available && t.name !== SUBAGENT_TOOL);
  const visionOn = spec.inspect_screenshot && modelInfo?.supports_vision !== false;
  const autoSelect = spec.auto_select ?? detail.auth_subject === "user";
  const capOn =
    capsList.filter((t) => spec.tool_names.includes(t.name)).length + (visionOn ? 1 : 0) + (spec.browser ? 1 : 0) + (autoSelect ? 1 : 0);

  const questions = spec.suggested_questions.filter((s) => s.trim());
  const mcpPicked = spec.tool_names.filter((n) => n.startsWith("mcp:"));
  const status =
    detail.status === "draft" ? (
      <Tag color="warning">{t("common.draft")}</Tag>
    ) : detail.status === "archived" ? (
      <Tag>{t("agent.archived")}</Tag>
    ) : (
      <Tag color="success">{t("studio.published", { version: detail.version })}</Tag>
    );
  const saveText =
    saveState === "saving"
      ? t("studio.saving")
      : saveState === "error"
        ? errorText(saveError, t("thread.saveFailed"))
        : hasDraft
          ? t("studio.autoSaved")
          : detail.status === "draft"
            ? t("studio.neverPublished")
            : t("studio.allPublished");
  const canPublish = !readOnly && (hasDraft || detail.status === "draft" || saveState === "saving");

  const moreItems = [
    { key: "dup", icon: <Icon name="copy" size={14} />, label: t("agent.duplicate") },
    ...(can(me, "settings:manage") && detail.status === "enabled" && !isDefault
      ? [{ key: "default", icon: <Icon name="star" size={14} />, label: t("agent.makeDefault") }]
      : []),
    ...(hasDraft && !readOnly ? [{ key: "discard", icon: <Icon name="retry" size={14} />, label: t("studio.discardUnpublished") }] : []),
    ...(isOwner && detail.status !== "archived"
      ? [{ type: "divider" as const }, { key: "archive", icon: <Icon name="archive" size={14} />, label: t("common.archive"), danger: true }]
      : []),
  ];

  return (
    <div className={styles.studio}>
      <header className={styles.head}>
        <Button type="text" icon={<Icon name="left" size={16} />} onClick={() => router.push("/agents")} aria-label={t("common.back")} />
        <button
          type="button"
          className={styles.avatar}
          style={{ background: avatarBackground(detail.avatar_key, detail.id) }}
          onClick={() => !readOnly && setDialog("basic")}
          title={readOnly ? detail.name : t("studio.editBasicsHint")}
        >
          {avatarLetter(detail.name)}
        </button>
        <div style={{ minWidth: 0 }}>
          <div className={styles.row} style={{ gap: 6 }}>
            <span className={styles.name}>{detail.name}</span>
            {!readOnly && (
              <Button size="small" type="text" icon={<Icon name="pencil" size={13} />} onClick={() => setDialog("basic")} aria-label={t("studio.editBasics")} />
            )}
            {status}
            {isDefault && <Tag color="processing">{t("agent.default")}</Tag>}
            {coEditors.length > 0 && (
              <Tooltip title={t("studio.coEditingHint")}>
                <Tag color="warning">{coEditorsText(coEditors)}</Tag>
              </Tooltip>
            )}
          </div>
          <div className={styles.saveState} style={saveState === "error" ? { color: "var(--danger)" } : undefined}>
            {readOnly ? t("studio.readOnly") : saveText}
          </div>
        </div>
        <span style={{ flex: 1 }} />
        {isOwner && (
          <Button icon={<Icon name="share" size={14} />} onClick={() => setDialog("share")}>
            {t("share.share")}
          </Button>
        )}
        <Button type="text" icon={<Icon name="clock" size={16} />} onClick={() => setDialog("versions")} title={t("studio.versions")} />
        <Dropdown
          trigger={["click"]}
          placement="bottomRight"
          menu={{
            items: moreItems,
            onClick: ({ key }) => {
              if (key === "dup") duplicate();
              if (key === "default")
                setDefault.mutate(detail.id, {
                  onSuccess: () => message.success(t("agent.madeDefault")),
                  onError: (e) => message.error(errorText(e)),
                });
              if (key === "discard") discard();
              if (key === "archive") archive();
            },
          }}
        >
          <Button type="text" icon={<Icon name="more" size={16} />} aria-label={t("common.more")} />
        </Dropdown>
        {readOnly ? (
          <Button type="primary" onClick={() => router.push(`/?agent=${detail.id}`)}>
            {t("agent.startChat")}
          </Button>
        ) : (
          <Button type="primary" disabled={!canPublish} onClick={() => setDialog("publish")}>
            {t("common.publish")}
          </Button>
        )}
      </header>

      <div className={styles.body}>
        <div className={styles.left}>
          <div className={styles.leftIn}>
            {publishError && (
              <Alert
                type="error"
                showIcon
                closable
                onClose={() => setPublishError(null)}
                message={
                  publishError.code === "INVALID_SPEC"
                    ? t("studio.invalidConfig")
                    : publishError.code === "INVALID_REFERENCE"
                      ? t("studio.invalidTools")
                      : t("studio.publishFailed")
                }
                description={errorText(publishError)}
              />
            )}

            {cli && spec.cli && (
              <Group
                title={t("studio.runtime")}
                summary={onDevice ? t("agent.ownComputer") : t("agent.sandbox")}
                open={open.env!}
                onToggle={() => toggle("env")}
              >
                <div style={{ display: "grid", gridTemplateColumns: "96px 1fr", rowGap: 10, fontSize: 13 }}>
                  <span style={{ color: "var(--fg-3)" }}>{t("studio.runsOn")}</span>
                  <span>
                    <Tag color={onDevice ? "green" : "blue"}>{onDevice ? t("agent.ownComputer") : t("agent.sandbox")}</Tag>
                    <span className={styles.hint}>{t("studio.fixedAfterCreation")}</span>
                  </span>
                  <span style={{ color: "var(--fg-3)" }}>CLI</span>
                  <span>
                    {spec.cli.cli_type} <span className={styles.hint}>{t("studio.fixedAfterCreation")}</span>
                  </span>
                  {onDevice && (
                    <>
                      <span style={{ color: "var(--fg-3)", paddingTop: 5 }}>{t("studio.projectAddress")}</span>
                      <div>
                        <Input
                          style={{ width: 320, fontFamily: "var(--mono)" }}
                          disabled={readOnly}
                          value={spec.cli.default_project_dir ?? ""}
                          placeholder="~/atlas-projects"
                          onChange={(e) => spec.cli && patch({ cli: { ...spec.cli, default_project_dir: e.target.value } })}
                        />
                        <p className={styles.hint} style={{ marginTop: 6 }}>
                          <Rich>{t.rich("studio.projectAddressHint", { code: <code>~</code> })}</Rich>
                        </p>
                      </div>
                    </>
                  )}
                </div>
              </Group>
            )}

            <Group
              title={t("studio.persona")}
              summary={spec.system_prompt ? t("studio.characters", { count: spec.system_prompt.length }) : t("studio.notFilled")}
              open={open.prompt!}
              onToggle={() => toggle("prompt")}
            >
              <Input.TextArea
                rows={9}
                value={spec.system_prompt}
                disabled={readOnly}
                onChange={(e) => patch({ system_prompt: e.target.value })}
                placeholder={t("studio.personaPlaceholder")}
              />
            </Group>

            <Group
              title={t("common.model")}
              summary={localLogin ? t("studio.cliLogin") : modelInfo ? modelLabel(modelInfo) : spec.model.model}
              open={open.model!}
              onToggle={() => toggle("model")}
            >
              {onDevice && (
                <div className={styles.choices} style={{ marginBottom: 12 }}>
                  {(
                    [
                      ["platform", t("studio.platformModel"), t("studio.platformModelHint")],
                      ["local_login", t("studio.cliLogin"), t("studio.cliLoginHint")],
                    ] as const
                  ).map(([v, title, desc]) => (
                    <Choice
                      key={v}
                      checked={(spec.cli?.model_source ?? "platform") === v}
                      title={title}
                      desc={desc}
                      disabled={readOnly}
                      onClick={() => spec.cli && patch({ cli: { ...spec.cli, model_source: v } })}
                    />
                  ))}
                </div>
              )}
              {!localLogin && (
              <>
              <div className={styles.row}>
                <Select
                  style={{ width: 300 }}
                  value={spec.model.model}
                  disabled={readOnly}
                  loading={modelsQ.isPending}
                  onChange={(model: string) => {
                    const info = models.find((m) => m.model === model);
                    setSpec((s) => ({ ...s, model: reconcileModelSpec({ ...s.model, model }, info) }));
                  }}
                  options={models.map((m) => ({
                    value: m.model,
                    label: modelLabel(m),
                    disabled: !m.is_available || !m.selectable,
                  }))}
                />
                <Button type="link" onClick={() => setShowParams((v) => !v)}>
                  {showParams ? t("studio.hideGeneration") : t("studio.generation")}
                </Button>
              </div>
              {modelsQ.data?.key && modelsQ.data.gateway_reachable && !modelInfo && (
                <Alert
                  type="error"
                  showIcon
                  style={{ marginTop: 10 }}
                  message={t("studio.modelUnusable")}
                />
              )}
              {modelsQ.data?.key?.status === "pending_models" && (
                <Alert
                  type="warning"
                  showIcon
                  style={{ marginTop: 10 }}
                  message={t("studio.noModel")}
                  description={t("studio.askModelAdmin")}
                />
              )}
              {showParams && (
                <div style={{ marginTop: 14 }}>
                  <div className={styles.grid2}>
                    <div>
                      <span className={styles.label}>{t("studio.maxTokens")}</span>
                      <InputNumber
                        style={{ width: "100%" }}
                        min={256}
                        max={modelInfo?.max_output_tokens ?? 128_000}
                        step={1024}
                        disabled={readOnly}
                        value={spec.model.max_output_tokens}
                        onChange={(v) => v && patchModel({ max_output_tokens: v })}
                      />
                    </div>
                  </div>
                  <div style={{ marginTop: 12 }}>
                    <ModelParamsForm
                      info={modelInfo}
                      disabled={readOnly}
                      value={spec.model.params ?? {}}
                      onChange={(params) => patchModel({ params })}
                    />
                  </div>
                </div>
              )}
              </>
              )}
            </Group>

            {cli ? (
              <Group
                title={t("studio.permissionMode")}
                summary={CLI_MODES.find((m) => m.value === (spec.cli?.permission_mode ?? "auto"))?.label}
                open={open.caps!}
                onToggle={() => toggle("caps")}
              >
                <div className={styles.choices}>
                  {CLI_MODES.map((m) => (
                    <Choice
                      key={m.value}
                      checked={(spec.cli?.permission_mode ?? "auto") === m.value}
                      title={m.label}
                      desc={m.hint}
                      disabled={readOnly}
                      onClick={() =>
                        spec.cli && patch({ cli: { ...spec.cli, permission_mode: m.value } })
                      }
                    />
                  ))}
                </div>
                {onDevice && (
                  <p className={styles.hint} style={{ marginTop: 8 }}>
                    {t("studio.localPolicyHint")}
                  </p>
                )}
                <BrowserCap
                  on={Boolean(spec.browser)}
                  disabled={readOnly}
                  hint={
                    onDevice
                      ? t("studio.localBrowserHint")
                      : undefined
                  }
                  onChange={(v) => patch({ browser: v })}
                />
                <ChartCap
                  on={spec.tool_names.includes(CHART_TOOL)}
                  onDevice={onDevice}
                  disabled={readOnly}
                  onChange={(v) =>
                    patch({
                      tool_names: v
                        ? [...spec.tool_names, CHART_TOOL]
                        : spec.tool_names.filter((n) => n !== CHART_TOOL),
                    })
                  }
                />
              </Group>
            ) : (
              <Group title={t("studio.capabilities")} summary={t("studio.enabledCount", { count: capOn })} open={open.caps!} onToggle={() => toggle("caps")}>
                {toolsQ.isPending && <Skeleton active paragraph={{ rows: 3 }} />}
                {capsList.map((t) => {
                  const on = spec.tool_names.includes(t.name);
                  return (
                    <div key={t.name} className={styles.cap}>
                      <span className={styles.capIcon}>
                        <Icon name={t.icon as IconName} size={16} />
                      </span>
                      <div className={styles.capText}>
                        <b>{t.display_name || t.name}</b>
                        <div>{t.description}</div>
                      </div>
                      <Switch
                        checked={on}
                        disabled={readOnly}
                        onChange={(v) =>
                          patch({
                            tool_names: v ? [...spec.tool_names, t.name] : spec.tool_names.filter((n) => n !== t.name),
                            ...(t.name === "bash" && !v ? { browser: false } : {}),
                          })
                        }
                      />
                    </div>
                  );
                })}
                <VisionCap
                  on={spec.inspect_screenshot}
                  vision={modelInfo?.supports_vision}
                  disabled={readOnly}
                  onChange={(v) => patch({ inspect_screenshot: v })}
                />
                <BrowserCap
                  on={Boolean(spec.browser)}
                  disabled={readOnly || Boolean(spec.sandbox?.image)}
                  hint={spec.sandbox?.image ? t("studio.customEnvNoBrowser") : undefined}
                  onChange={(v) =>
                    patch({
                      browser: v,
                      ...(v && !spec.tool_names.includes("bash")
                        ? { tool_names: [...spec.tool_names, "bash"] }
                        : {}),
                    })
                  }
                />
                <AutoSelectCap
                  on={autoSelect}
                  ownIdentity={detail.auth_subject === "agent"}
                  disabled={readOnly}
                  onChange={(v) => patch({ auto_select: v })}
                />
              </Group>
            )}

            <Group title={t("studio.knowledge")} summary={knowledgeSummary(spec.knowledge)} open={open.knowledge!} onToggle={() => toggle("knowledge")}>
              <KnowledgeSection
                value={spec.knowledge}
                readOnly={readOnly}
                agentId={agentId}
                authSubject={detail.auth_subject}
                kind={spec.kind ?? "native"}
                onChange={(knowledge) => patch({ knowledge })}
              />
            </Group>

            <Group
              title={t("common.skill")}
              summary={spec.skills.length ? spec.skills.map((s) => s.slug).join(t("common.listSeparator")) : t("studio.notAdded")}
              open={open.skills!}
              onToggle={() => toggle("skills")}
            >
              {onDevice ? (
                <p className={styles.hint}>{t("studio.localSkillsNote")}</p>
              ) : (
                <>
                  <p className={styles.hint}>{t("studio.skillsHint")}</p>
                  <SkillsSection
                    bare
                    skills={spec.skills}
                    catalog={skillCatalogQ.data}
                    readOnly={readOnly}
                    onChange={(skills) => patch({ skills })}
                  />
                </>
              )}
            </Group>

            <Group
              title={t("studio.tools")}
              summary={mcpPicked.length ? t("studio.selectedCount", { count: mcpPicked.length }) : t("studio.notAdded")}
              open={open.tools!}
              onToggle={() => toggle("tools")}
            >
              <p className={styles.hint}>{t("studio.toolsHint")}</p>
              <McpToolsSection
                bare
                tools={(toolsQ.data?.data ?? []).filter((t) => t.kind === "mcp")}
                subject={toolsQ.data?.mcp_subject ?? null}
                servers={mcpServersQ.data?.data ?? []}
                picked={spec.tool_names}
                brought={broughtBy(spec.skills, skillCatalogQ.data)}
                digests={spec.mcp_tool_digests ?? {}}
                policy={spec.mcp_drift_policy ?? "warn"}
                readOnly={readOnly}
                onToggle={(name, on) =>
                  patch({ tool_names: on ? [...spec.tool_names, name] : spec.tool_names.filter((n) => n !== name) })
                }
                onPolicy={(mcp_drift_policy) => patch({ mcp_drift_policy })}
              />
            </Group>

            {!cli && (
              <Group
                title={t("studio.subAgents")}
                summary={spec.subagents.length ? spec.subagents.map((s) => s.name).join(t("common.listSeparator")) : t("studio.notAdded")}
                open={open.collab!}
                onToggle={() => toggle("collab")}
              >
                <p className={styles.hint}>{t("studio.subAgentsHint")}</p>
                <SubagentPicker
                  spec={spec}
                  agentId={agentId}
                  readOnly={readOnly}
                  candidates={candidatesQ.data?.data ?? []}
                  onChange={(subagents) => patch({ subagents })}
                />
              </Group>
            )}

            <Group
              title={t("studio.suggested")}
              summary={questions.length ? t("studio.suggestedCount", { count: questions.length }) : t("studio.notAdded")}
              open={open.questions!}
              onToggle={() => toggle("questions")}
            >
              <p className={styles.hint}>{t("studio.suggestedHint")}</p>
              <SuggestedQuestions
                value={spec.suggested_questions}
                readOnly={readOnly}
                onChange={(suggested_questions) => patch({ suggested_questions })}
              />
            </Group>

            {!cli && (
              <Group
                title={t("studio.completion")}
                summary={spec.completion.trim() ? t("studio.completionOn") : t("studio.completionOff")}
                open={open.completion!}
                onToggle={() => toggle("completion")}
              >
                <p className={styles.hint}>{t("studio.completionHint")}</p>
                <Input.TextArea
                  aria-label={t("studio.completion")}
                  autoSize={{ minRows: 3, maxRows: 10 }}
                  disabled={readOnly}
                  value={spec.completion}
                  maxLength={specLimits?.completion_chars}
                  showCount={specLimits != null}
                  style={{ marginBottom: 18 }}
                  placeholder={t("studio.completionExample")}
                  onChange={(e) => patch({ completion: e.target.value })}
                />
              </Group>
            )}

            {botsQ.data?.enabled && (
              <Group
                title={t("common.bot")}
                summary={t("studio.addedCount", { count: botsQ.data.channels.filter((c) => c.bot).length })}
                open={open.bots!}
                onToggle={() => toggle("bots")}
              >
                <BotsSection agentId={agentId} />
              </Group>
            )}

            <Group title={t("common.advancedSettings")} open={open.advanced!} onToggle={() => toggle("advanced")}>
              {!cli && (
                <div style={{ marginBottom: 18 }}>
                  <span className={styles.label}>{t("studio.confirmMode")}</span>
                  <p className={styles.hint}>{t("studio.confirmModeHint")}</p>
                  <Checkbox.Group
                    disabled={readOnly}
                    value={spec.approval.allowed_modes}
                    onChange={(picked) => {
                      const allowed = APPROVAL_MODES.map((m) => m.value).filter((m) => (picked as ApprovalMode[]).includes(m));
                      if (!allowed.some((m) => m !== "plan")) return;
                      const current = spec.approval.default_mode;
                      patch({
                        approval: {
                          allowed_modes: allowed,
                          default_mode: allowed.includes(current) ? current : allowed[0]!,
                        },
                      });
                    }}
                    style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 10 }}
                  >
                    {APPROVAL_MODES.map((m) => (
                      <Checkbox key={m.value} value={m.value}>
                        <b>{m.label}</b>
                        <span style={{ marginLeft: 8, fontSize: 12.5, color: "var(--fg-3)" }}>{m.hint}</span>
                      </Checkbox>
                    ))}
                  </Checkbox.Group>
                  <span className={styles.label}>{t("agent.default")}</span>
                  <Segmented
                    disabled={readOnly}
                    value={spec.approval.default_mode}
                    options={APPROVAL_MODES.filter((m) => (spec.approval.allowed_modes ?? []).includes(m.value)).map((m) => ({
                      value: m.value,
                      label: m.label,
                    }))}
                    onChange={(v) => patch({ approval: { ...spec.approval, default_mode: v as ApprovalMode } })}
                  />
                </div>
              )}

              <div style={{ marginBottom: 18 }}>
                <span className={styles.label}>{t("studio.dataAccess")}</span>
                <div className={styles.choices}>
                  <Choice
                    checked={detail.auth_subject === "user"}
                    title={t("studio.asUser")}
                    desc={t("studio.asUserHint")}
                    disabled={!isOwner || setSubject.isPending}
                    onClick={() => switchIdentity("user")}
                  />
                  <Choice
                    checked={detail.auth_subject === "agent"}
                    title={t("studio.asAgent")}
                    desc={
                      onDevice
                        ? t("studio.asAgentLocal")
                        : t("studio.asAgentHint")
                    }
                    disabled={!isOwner || setSubject.isPending || onDevice}
                    onClick={() => switchIdentity("agent")}
                  />
                </div>
                {!isOwner && <p className={styles.hint} style={{ marginTop: 6 }}>{t("studio.ownerOnly")}</p>}
                {detail.auth_subject === "agent" && <IdentityPanel agentId={detail.id} />}
                {!onDevice && <CredentialSummaryLine agentId={detail.id} actsAsItself={detail.auth_subject === "agent"} />}
              </div>

              <div className={styles.grid2}>
                {!cli && (
                  <div>
                    <span className={styles.label}>{t("studio.environment")}</span>
                    <Input
                      disabled={readOnly}
                      value={spec.sandbox?.image ?? ""}
                      placeholder={t("studio.defaultEnvironment")}
                      onChange={(e) => patch({ sandbox: { profile: spec.sandbox?.profile ?? "strict", image: e.target.value } })}
                    />
                  </div>
                )}
                <div>
                  <span className={styles.label}>{t("studio.maxSteps")}</span>
                  <InputNumber
                    style={{ width: "100%" }}
                    min={1}
                    disabled={readOnly}
                    value={spec.limits.max_steps}
                    onChange={(v) => v && patchLimits({ max_steps: v })}
                  />
                </div>
                <div>
                  <span className={styles.label}>{t("studio.maxUsage")}</span>
                  <InputNumber
                    style={{ width: "100%" }}
                    min={1000}
                    step={10_000}
                    disabled={readOnly}
                    value={spec.limits.max_total_tokens}
                    onChange={(v) => v && patchLimits({ max_total_tokens: v })}
                  />
                </div>
              </div>
            </Group>
          </div>
        </div>

        {readOnly ? (
          <aside className={styles.preview}>
            <div className={styles.previewEmpty}>
              <Icon name="lock" size={24} />
              <div style={{ marginTop: 8 }}>{t("studio.editorsOnly")}</div>
            </div>
          </aside>
        ) : (
          <Preview agentId={agentId} flush={flush} name={detail.name} onDevice={onDevice} />
        )}
      </div>

      {dialog === "basic" && <BasicInfoModal detail={detail} onClose={() => setDialog(null)} />}
      {dialog === "share" && (
        <Modal open title={t("share.share")} footer={null} width={640} onCancel={() => setDialog(null)}>
          <SharingPanel detail={detail} />
        </Modal>
      )}
      {dialog === "versions" && (
        <VersionsDrawer
          detail={detail}
          hasDraft={hasDraft}
          onClose={() => setDialog(null)}
          onRestore={(raw, v) => {
            setSpec(raw as ResolvedSpec);
            setDialog(null);
            message.success(t("studio.restored", { version: v }));
          }}
        />
      )}
      {dialog === "publish" && (
        <PublishModal
          busy={publishing}
          firstTime={detail.status === "draft"}
          onClose={() => setDialog(null)}
          onPublish={(note) => void publish(note)}
        />
      )}
    </div>
  );
}

function SuggestedQuestions({
  value,
  readOnly,
  onChange,
}: {
  value: string[];
  readOnly: boolean;
  onChange: (v: string[]) => void;
}) {
  const limits = useSpecLimits().data;
  const full = limits != null && value.length >= limits.max_suggested_questions;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {value.map((q, i) => (
        <Space.Compact key={i} block>
          <Input
            value={q}
            disabled={readOnly}
            maxLength={limits?.suggested_question_chars}
            placeholder={t("studio.suggestedExample")}
            onChange={(e) => onChange(value.map((x, j) => (j === i ? e.target.value : x)))}
          />
          {!readOnly && <Button onClick={() => onChange(value.filter((_, j) => j !== i))}>{t("common.remove")}</Button>}
        </Space.Compact>
      ))}
      {!readOnly && (
        <div>
          <Button size="small" disabled={full} onClick={() => onChange([...value, ""])}>
            {t("studio.addOne")}
          </Button>
          {limits != null && <span className={styles.hint} style={{ marginLeft: 8 }}>{t("studio.suggestedLimit", { max: limits.max_suggested_questions })}</span>}
        </div>
      )}
      {readOnly && value.length === 0 && <span className={styles.hint}>{t("studio.noneAdded")}</span>}
    </div>
  );
}

function SubagentPicker({
  spec,
  agentId,
  readOnly,
  candidates,
  onChange,
}: {
  spec: ResolvedSpec;
  agentId: string;
  readOnly: boolean;
  candidates: { id: string; name: string; description: string }[];
  onChange: (subagents: ResolvedSpec["subagents"]) => void;
}) {
  const qc = useQueryClient();
  const [adding, setAdding] = useState(false);

  const add = async (id: string) => {
    setAdding(true);
    try {
      const src = await qc.fetchQuery({
        queryKey: qk.agents.detail(id),
        queryFn: () => http.get(`/v1/agents/${id}`),
      });
      const s = src.spec as unknown as ResolvedSpec;
      onChange([
        ...spec.subagents,
        {
          name: src.slug,
          description: src.description,
          system_prompt: s.system_prompt ?? "",
          model: s.model,
          tool_names: s.tool_names ?? [],
          session_mode: "persistent",
          kind: s.kind ?? "native",
          cli: s.kind === "cli" ? s.cli : null,
          compaction: null,
          source_agent_id: src.id,
          skills: s.skills ?? [],
          mcp_tool_digests: {},
          mcp_drift_policy: s.mcp_drift_policy ?? "warn",
        },
      ]);
    } finally {
      setAdding(false);
    }
  };

  const names = new Map(candidates.map((c) => [c.id, c.name]));
  return (
    <>
      {spec.subagents.map((sub, i) => (
        <div key={sub.name} className={styles.sub}>
          <span className={styles.capIcon} style={{ background: "var(--info-soft)", color: "var(--info)" }}>
            <Icon name="bot" size={16} />
          </span>
          <div className={styles.capText}>
            <b>{(sub.source_agent_id && names.get(sub.source_agent_id)) || sub.name}</b>
            <div>{sub.description || t("studio.subAgentNoDescription")}</div>
          </div>
          {!readOnly && (
            <Button size="small" type="text" danger onClick={() => onChange(spec.subagents.filter((_, j) => j !== i))}>
              {t("common.remove")}
            </Button>
          )}
        </div>
      ))}
      {!readOnly && (
        <Select
          style={{ width: "100%", marginTop: spec.subagents.length ? 10 : 0 }}
          placeholder={t("studio.addPublishedAgent")}
          value={null}
          loading={adding}
          showSearch
          optionFilterProp="label"
          onChange={(id: string) => void add(id)}
          options={candidates
            .filter((a) => a.id !== agentId && !spec.subagents.some((s) => s.source_agent_id === a.id))
            .map((a) => ({ value: a.id, label: a.name }))}
          notFoundContent={t("studio.noAgentsToAdd")}
        />
      )}
      {spec.subagents.length > 0 && (
        <p className={styles.hint} style={{ marginTop: 10 }}>
          {t("studio.subAgentSnapshot")}
        </p>
      )}
    </>
  );
}
