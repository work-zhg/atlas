"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { ApiError, type ChatRef } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, Tag } from "antd";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { t } from "../i18n";
import { qk } from "../api/keys";
import { resolveModel, selectableModels, useAgentModels } from "../api/models";
import { useCancelRun, type SubmitRun } from "../api/runs";
import { flattenMessages, useMessages, useThread } from "../api/threads";
import type { Message } from "../api/types";
import { avatarBackground, avatarLetter } from "../lib/avatar";
import type { ApprovalMode } from "../lib/events";
import { interjectionsIn, refsOf, textOf } from "../lib/conversation";
import { isStreamDone, type RunState } from "../lib/run-reducer";
import { ChangeCard, HiddenCard } from "../references/ChangeCard";
import { ChatContext } from "../references/chat";
import { sourcesFor, type Changes, type ReferenceSource } from "../references/source";
import { SourceButton } from "../references/SourceButton";
import { useChanges } from "../references/useChanges";
import { useBroughtDraft, useReferences, useRefsFromPages } from "../references/useReferences";
import styles from "./chat.module.css";
import { Composer, type ComposerFill } from "./Composer";
import { MessageStream, type AttachedCard } from "./MessageStream";
import { ModelPicker } from "./ModelPicker";
import { ModePicker } from "./ModePicker";
import { QueuedInputs } from "./QueuedInputs";
import { ConversationReadOnly } from "./readOnly";
import { TaskDraftCard, type RenderTaskDraft } from "./taskDraft";
import { KeepUnfolded } from "./unfolded";
import { useInterjection } from "./useInterjection";
import { useSay } from "./useSay";
import { useSent } from "./useSent";
import { useThreadStream } from "./useThreadStream";

export interface ConversationStreamState {
  running: boolean;
  filesWritten: number;
  state: RunState;
}

export interface ThreadConversationProps {
  threadId: string;
  readOnly?: boolean;
  submitRun?: SubmitRun;
  readOnlyHint?: ReactNode;
  denied?: ReactNode;
  headerExtra?: ReactNode | ((sources: ReactNode) => ReactNode);
  notice?: ReactNode;
  onStreamState?: (s: ConversationStreamState) => void;
  onAgentClick?: (agentId: string) => void;
  uploadFile?: (file: File) => Promise<string>;
  feedback?: boolean;
  regenerate?: boolean;
  modelPicker?: boolean;
  failureHint?: ReactNode;
  hideHeader?: boolean;
  beforeSend?: () => Promise<void>;
  placeholder?: string;
  hideModePicker?: boolean;
  renderUserMessage?: (message: Message, text: string, runId: string | null) => ReactNode | undefined;
  renderTaskDraft?: RenderTaskDraft;
}

function withAttachments(text: string, paths: string[]): string {
  if (paths.length === 0) return text;
  return t("chat.withAttachments", { text, paths: paths.map((p) => `- ${p}`).join("\n") });
}

const RETRY_TEXT = t("chat.continue");

function cardsOf(source: ReferenceSource, { projects, changes, hidden }: Changes): AttachedCard[] {
  const known = new Map(projects.map((p) => [p.id, p]));
  return [
    ...changes.flatMap((change) => {
      const project = known.get(change.project_id);
      return project ? [{ key: change.commit, at: change.at, card: <ChangeCard source={source} project={project} change={change} /> }] : [];
    }),
    ...hidden.map((at) => ({ key: `${source.system}|${at}`, at, card: <HiddenCard /> })),
  ];
}

export function ThreadConversation({
  threadId,
  readOnly = false,
  submitRun,
  readOnlyHint,
  denied,
  headerExtra,
  notice,
  onStreamState,
  onAgentClick,
  uploadFile,
  feedback = false,
  regenerate = false,
  modelPicker = false,
  failureHint,
  hideHeader = false,
  beforeSend,
  placeholder = t("chat.placeholder"),
  hideModePicker = false,
  renderUserMessage,
  renderTaskDraft,
}: ThreadConversationProps) {
  const threadQ = useThread(threadId);
  const messagesQ = useMessages(threadId);
  const messages = useMemo(() => flattenMessages(messagesQ.data?.pages), [messagesQ.data]);
  const cancelRun = useCancelRun();

  const { state, reconnecting, streamError } = useThreadStream({ threadId });
  const activeRunId = state.activeRunId;
  const running = Boolean(activeRunId) && !isStreamDone(state.status);
  const sent = useSent(threadQ.data, threadId, messages, activeRunId);

  useEffect(() => {
    onStreamState?.({ running, filesWritten: state.files.length, state });
  }, [running, state, onStreamState]);

  const approval = threadQ.data?.approval;
  const [pickedMode, setPickedMode] = useState<ApprovalMode | null>(null);
  useEffect(() => setPickedMode(null), [threadId, approval?.mode]);
  const qc = useQueryClient();
  const wasRunning = useRef(running);
  useEffect(() => {
    if (wasRunning.current && !running) {
      void qc.invalidateQueries({ queryKey: qk.threads.detail(threadId) });
    }
    wasRunning.current = running;
  }, [running, threadId, qc]);

  const modelChoice = modelPicker ? threadQ.data?.model_choice : undefined;
  const [pickedModel, setPickedModel] = useState<string | null>(null);
  useEffect(() => setPickedModel(null), [threadId, threadQ.data?.model]);
  const modelsQ = useAgentModels(threadQ.data?.agent_id, Boolean(modelChoice));
  const listedModels = selectableModels(modelsQ.data);
  const resolved = modelChoice?.switchable ? resolveModel(pickedModel, modelChoice.model, listedModels) : undefined;
  const sendModel = pickedModel ?? (resolved?.replaced ? resolved.model : null);

  const liveTag = !running
    ? null
    : state.pendingApprovals.some((a) => a.kind === "question")
      ? { label: t("chat.waitingAnswer"), color: "warning" }
      : state.pendingApprovals.length > 0
        ? { label: t("chat.waitingApproval"), color: "warning" }
      : state.status === "suspended"
        ? { label: t("chat.waitingSubAgents"), color: "processing" }
        : { label: t("common.running"), color: "success" };

  const interjectable = Boolean(threadQ.data) && !submitRun && !readOnly && threadQ.data?.model_choice?.switchable !== false;
  const { say, error: sendError } = useSay({
    threadId,
    running,
    interject: interjectable,
    sent,
    submitRun,
    approvalMode: pickedMode ?? undefined,
    model: sendModel ?? undefined,
  });

  const [uploadError, setUploadError] = useState<ReactNode>(null);
  const handleSend = useCallback(
    async (text: string, files: File[] = [], refs: ChatRef[] = []) => {
      await beforeSend?.();
      setUploadError(null);
      let paths: string[] = [];
      try {
        paths = uploadFile ? await Promise.all(files.map((f) => uploadFile(f))) : [];
      } catch (e) {
        setUploadError(errorText(e));
        throw e;
      }
      await say([{ type: "text", text: withAttachments(text, paths) }], refs);
    },
    [uploadFile, beforeSend, say],
  );

  const lastQuestion = useMemo(() => {
    const interjected = interjectionsIn(messages);
    for (let i = messages.length - 1; i >= 0; i--) {
      const m = messages[i]!;
      if (m.role !== "user" || interjected.has(m.id)) continue;
      const text = textOf(m.content);
      if (text) return { text, refs: refsOf(m.content) };
    }
    return undefined;
  }, [messages]);
  const onRegenerate =
    regenerate && lastQuestion && !running && !readOnly
      ? () => void handleSend(lastQuestion.text, [], lastQuestion.refs).catch(() => undefined)
      : undefined;
  const [fill, setFill] = useState<ComposerFill>();
  const refsHere = !hideHeader && !readOnly ? threadId : null;
  const references = useReferences(threadId);
  useRefsFromPages(refsHere, references.add);
  useBroughtDraft(({ refs }) => refs.forEach(references.add));
  const onReuse = !readOnly
    ? (text: string, refs: ChatRef[]) => {
        setFill({ text, seq: Date.now() });
        references.replace(refs);
      }
    : undefined;
  const addReference = references.add;
  const putBack = useCallback(
    (content: Message["content"]) => {
      setFill({ text: textOf(content), seq: Date.now(), add: true });
      refsOf(content).forEach(addReference);
    },
    [addReference],
  );
  const interjection = useInterjection({
    threadId,
    enabled: interjectable,
    running,
    delivered: state.inputs,
    cancel: () => (activeRunId ? cancelRun.mutateAsync(activeRunId) : Promise.resolve()),
    send: (content) => say(content.filter((b) => b.type !== "reference"), refsOf(content)),
    putBack,
  });
  const onRetry = !running && !readOnly ? () => void handleSend(RETRY_TEXT).catch(() => undefined) : undefined;

  const modeSelector = approval && !hideModePicker && (
    <ModePicker
      value={pickedMode ?? (approval.mode as ApprovalMode)}
      allowed={approval.allowed_modes as ApprovalMode[]}
      onChange={setPickedMode}
      disabled={running}
    />
  );

  const modelSelector = modelChoice && (
    <ModelPicker
      value={resolved?.model ?? modelChoice.model}
      defaultModel={modelChoice.default_model}
      models={modelChoice.switchable ? listedModels : (modelsQ.data?.data ?? [])}
      replaced={resolved?.replaced}
      onChange={setPickedModel}
      loading={modelsQ.isPending && modelsQ.isFetching}
      disabled={running}
      locked={modelChoice.switchable ? undefined : t("chat.cliModelLocked")}
    />
  );
  const toolbar =
    modelSelector || modeSelector ? (
      <>
        {modelSelector}
        {modeSelector}
      </>
    ) : undefined;

  const agent = threadQ.data;
  const skills = agent?.skills;
  const sources = useMemo(() => sourcesFor(skills ?? []), [skills]);
  const changes = useChanges(sources, threadId, running);
  const attached = sources.flatMap((s, i) => (changes[i]?.data ? cardsOf(s, changes[i].data) : []));
  const mentioned = useMemo(() => [...messages].reverse().flatMap((m) => refsOf(m.content)), [messages]);
  if (denied && threadQ.error instanceof ApiError && [403, 404].includes(threadQ.error.status)) return <>{denied}</>;

  const sourceButtons = sources.map((source, i) => (
    <SourceButton
      key={source.system}
      source={source}
      references={readOnly ? undefined : references}
      mentioned={mentioned}
      changes={changes[i]}
      actsAs={agent?.acts_as ?? undefined}
    />
  ));

  return (
    <ConversationReadOnly.Provider value={readOnly}>
    <ChatContext.Provider value={refsHere}>
    <TaskDraftCard.Provider value={renderTaskDraft}>
    <section className={`${styles.pane} ${styles.chat}`} aria-label={t("chat.title")}>
      {!hideHeader && (
      <header className={`${styles.paneHead} ${styles.chatHead}`}>
        <div className={styles.chatHeadLeft}>
          {agent ? (
            <>
              <span className={styles.chatTitle} title={agent.title}>
                {agent.title || t("common.newChat")}
              </span>
              {(() => {
                const chip = (
                  <>
                    <span
                      className={styles.agentAvatar}
                      style={{ background: avatarBackground(agent.agent_avatar_key, agent.agent_id), width: 16, height: 16, fontSize: 9, borderRadius: 5 }}
                      aria-hidden="true"
                    >
                      {avatarLetter(agent.agent_name)}
                    </span>
                    <span style={{ fontSize: 12.5, fontWeight: 550 }}>{agent.agent_name}</span>
                  </>
                );
                return onAgentClick ? (
                  <button type="button" className={styles.agentChip} onClick={() => onAgentClick(agent.agent_id)} title={t("chat.viewAgent")}>
                    {chip}
                  </button>
                ) : (
                  <span className={styles.agentChip}>{chip}</span>
                );
              })()}
              {liveTag && (
                <Tag color={liveTag.color} style={{ marginInlineEnd: 0 }}>
                  {liveTag.label}
                </Tag>
              )}
            </>
          ) : (
            <span style={{ color: "var(--fg-3)", fontSize: 13 }}>{threadQ.isLoadingError ? t("chat.title") : t("chat.loading")}</span>
          )}
        </div>
        <div style={{ marginLeft: "auto" }}>
          {typeof headerExtra === "function" ? headerExtra(sourceButtons) : (<>{sourceButtons}{headerExtra}</>)}
        </div>
      </header>
      )}

      {(threadQ.isLoadingError || messagesQ.isLoadingError) && (
        <div style={{ maxWidth: 820, margin: "var(--s-5) auto 0", padding: "0 var(--s-6)", width: "100%" }}>
          <ErrorBox
            error={threadQ.error ?? messagesQ.error}
            onRetry={() => void Promise.all([threadQ.refetch(), messagesQ.refetch()])}
          />
        </div>
      )}

      <KeepUnfolded>
        <MessageStream
          messages={messages}
          loading={messagesQ.isPending}
          hasMore={Boolean(messagesQ.hasNextPage)}
          loadingMore={messagesQ.isFetchingNextPage}
          onLoadMore={() => void messagesQ.fetchNextPage()}
          live={activeRunId ? state : undefined}
          liveRunId={activeRunId}
          agentName={agent?.agent_name ?? t("chat.assistant")}
          agentAvatarKey={agent?.agent_avatar_key ?? "general"}
          agentId={agent?.agent_id}
          reconnecting={reconnecting}
          streamError={streamError}
          threadId={threadId}
          feedback={feedback}
          onRegenerate={onRegenerate}
          onRetry={onRetry}
          onReuse={onReuse}
          failureHint={failureHint}
          renderUserMessage={renderUserMessage}
          slowStart={agent?.model_choice?.switchable === false}
          queued={sent.queued}
          asked={sent.asked}
          attached={attached}
        />
      </KeepUnfolded>

      {notice && (
        <div style={{ maxWidth: 820, margin: "0 auto", padding: "0 var(--s-6)", width: "100%" }}>{notice}</div>
      )}

      {uploadError && (
        <div style={{ maxWidth: 820, margin: "0 auto var(--s-3)", padding: "0 var(--s-6)", width: "100%" }}>
          <Alert type="error" showIcon message={t("chat.uploadFailed")} description={uploadError} closable onClose={() => setUploadError(null)} />
        </div>
      )}

      {sendError && (
        <div style={{ maxWidth: 820, margin: "0 auto var(--s-3)", padding: "0 var(--s-6)", width: "100%" }}>
          <Alert type="error" showIcon message={t("chat.sendFailed")} description={errorText(sendError)} closable />
        </div>
      )}

      {readOnly ? (
        readOnlyHint && (
          <div style={{ padding: "var(--s-3) var(--s-6)", color: "var(--fg-3)", fontSize: 12.5, textAlign: "center" }}>
            {readOnlyHint}
          </div>
        )
      ) : (
        <Composer
          running={running}
          interject={interjectable}
          above={<QueuedInputs interjection={interjection} needsDecision={state.pendingApprovals.length > 0} />}
          sending={sent.sending}
          onSend={handleSend}
          onCancel={() => activeRunId && cancelRun.mutate(activeRunId)}
          toolbar={toolbar}
          placeholder={running && interjectable ? t("input.placeholder") : placeholder}
          acceptFiles={Boolean(uploadFile)}
          draftKey={threadId}
          foot={hideHeader ? undefined : t("chat.disclaimer")}
          fill={fill}
          sources={sources}
          references={references}
        />
      )}
    </section>
    </TaskDraftCard.Provider>
    </ChatContext.Provider>
    </ConversationReadOnly.Provider>
  );
}
