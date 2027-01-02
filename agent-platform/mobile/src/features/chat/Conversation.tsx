import { useFocusEffect, useNavigation, useRouter } from "expo-router";
import { DrawerActions } from "expo-router/react-navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ComponentRef, type ReactNode } from "react";
import { Modal, ScrollView, StyleSheet, Text, TextInput, View, type NativeScrollEvent, type NativeSyntheticEvent } from "react-native";
import { KeyboardAvoidingView } from "react-native-keyboard-controller";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { qk } from "@atlas/chat-ui/src/api/keys";
import { useCancelRun } from "@atlas/chat-ui/src/api/runs";
import { flattenMessages, useMessages, useThread } from "@atlas/chat-ui/src/api/threads";
import type { Message, Thread } from "@atlas/chat-ui/src/api/types";
import { useInterjection } from "@atlas/chat-ui/src/chat/useInterjection";
import { useSay } from "@atlas/chat-ui/src/chat/useSay";
import { useSent } from "@atlas/chat-ui/src/chat/useSent";
import { useThreadStream } from "@atlas/chat-ui/src/chat/useThreadStream";
import { useViewing } from "@atlas/chat-ui/src/chat/useViewing";
import { useAtlasHttp } from "@atlas/chat-ui/src/client";
import { interjectionsIn, planConversation, textOf, waitsFor } from "@atlas/chat-ui/src/lib/conversation";
import type { ApprovalMode } from "@atlas/chat-ui/src/lib/events";
import { compactNumber, durationMs } from "@atlas/chat-ui/src/lib/format";
import { progressOf } from "@atlas/chat-ui/src/lib/progress";
import { isStreamDone, type RunState, type SubagentRun, type ToolCall } from "@atlas/chat-ui/src/lib/run-reducer";
import { t } from "@/i18n";
import { uploadThreadFile, useDeleteThread, useDeviceChanges, useRenameThread, useThreadFiles, withAttachments } from "@/api/queries";
import { Avatar, Banner, Button, Header, Icon, IconButton, Loading, Sheet, SheetRow, Tag, useToast } from "@/components/ui";
import { Rich } from "@/components/Rich";
import { FilesSheet } from "@/features/files/FilesSheet";
import { useSession } from "@/lib/session";
import { useAppActive } from "@/lib/useAppActive";
import { C, F, MONO } from "@/theme";
import { Composer, type Attachment } from "./Composer";
import { ChatCtx, findSubagent, type ChatCtxValue } from "./context";
import { subStatusOf } from "./cards";
import { ModelPill, ModePill, MessageActions } from "./pickers";
import { QueuedInputs } from "./QueuedInputs";
import { StepSheet } from "./Steps";
import { ProgressLine } from "./ThinkingBlock";
import { AssistantTurnBody, TurnEnd, TurnTimeline } from "./Timeline";

export function Conversation({ threadId }: { threadId: string }) {
  const router = useRouter();
  const navigation = useNavigation();
  const toast = useToast();
  const insets = useSafeAreaInsets();
  const { client } = useSession();
  const http = useAtlasHttp();
  const qc = useQueryClient();

  const threadQ = useThread(threadId);
  const thread = threadQ.data;
  const device = thread?.device ?? undefined;
  useQuery({
    queryKey: qk.threads.detail(threadId),
    queryFn: () => http.get(`/v1/threads/${threadId}`),
    enabled: Boolean(device),
    refetchInterval: 15_000,
  });
  const messagesQ = useMessages(threadId);
  const messages = useMemo(() => flattenMessages(messagesQ.data?.pages), [messagesQ.data]);
  const cancelRun = useCancelRun();
  const { state, reconnecting, streamError } = useThreadStream({ threadId });
  const activeRunId = state.activeRunId;
  const running = Boolean(activeRunId) && !isStreamDone(state.status);
  const sent = useSent(thread, threadId, messages, activeRunId);
  useViewing(threadId, running, useAppActive());
  const live = activeRunId ? state : undefined;
  const liveRef = useRef(live);
  liveRef.current = live;
  const plan = planConversation(messages, live, activeRunId);
  const progress = live && progressOf(live);
  const justAsked = sent.asked && (
    <View style={s.userRow}>
      <Text selectable style={s.bubble}>
        {textOf(sent.asked.content)}
      </Text>
    </View>
  );

  const deviceOnline = device?.status === "online";
  const filesQ = useThreadFiles(threadId, running, !device);
  const changesQ = useDeviceChanges(threadId, Boolean(device) && deviceOnline);
  const fileCount = device ? changesQ.data?.entries.length ?? 0 : filesQ.data?.data.length ?? 0;
  const filePaths = useMemo(() => new Set(filesQ.data?.data.map((f) => f.path) ?? []), [filesQ.data]);
  const resolveFile = useCallback(
    (toolPath: string) => {
      const rel = toolPath.replace(/^\/+/, "");
      return filePaths.has(rel) ? rel : null;
    },
    [filePaths],
  );

  const approval = thread?.approval;
  const [pickedMode, setPickedMode] = useState<ApprovalMode | null>(null);
  useEffect(() => setPickedMode(null), [threadId, approval?.mode]);
  const modelChoice = thread?.model_choice;
  const [pickedModel, setPickedModel] = useState<string | null>(null);
  useEffect(() => setPickedModel(null), [threadId, thread?.model]);
  const wasRunning = useRef(running);
  useEffect(() => {
    if (wasRunning.current && !running) void qc.invalidateQueries({ queryKey: qk.threads.detail(threadId) });
    wasRunning.current = running;
  }, [running, threadId, qc]);

  const interjectable = Boolean(thread) && modelChoice?.switchable !== false;
  const { say } = useSay({
    threadId,
    running,
    interject: interjectable,
    sent,
    approvalMode: pickedMode ?? undefined,
    model: pickedModel ?? undefined,
  });
  const [fill, setFill] = useState<{ text: string; seq: number; add?: boolean }>();
  const putBack = useCallback((content: Message["content"]) => setFill({ text: textOf(content), seq: Date.now(), add: true }), []);
  const interjection = useInterjection({
    threadId,
    enabled: interjectable,
    running,
    delivered: state.inputs,
    cancel: () => (activeRunId ? cancelRun.mutateAsync(activeRunId) : Promise.resolve()),
    send: say,
    putBack,
  });

  const handleSend = useCallback(
    async (text: string, files: Attachment[]) => {
      let paths: string[] = [];
      try {
        paths = await Promise.all(files.map((f) => uploadThreadFile(client, threadId, f)));
      } catch (e) {
        toast(t("chat.uploadFailed", { message: (e as Error).message }));
        throw e;
      }
      try {
        await say([{ type: "text", text: withAttachments(text, paths) }]);
      } catch (e) {
        toast(t("chat.sendFailed", { message: (e as Error).message }));
        throw e;
      }
    },
    [client, threadId, say, toast],
  );
  const onSay = running ? undefined : (text: string) => void handleSend(text, []).catch(() => undefined);
  const lastQuestion = useMemo(() => {
    const interjected = interjectionsIn(messages);
    for (let i = messages.length - 1; i >= 0; i--) {
      const m = messages[i]!;
      if (m.role !== "user" || interjected.has(m.id)) continue;
      const text = m.content.filter((b) => b.type === "text" && typeof b.text === "string").map((b) => b.text as string).join("");
      if (text) return text;
    }
    return undefined;
  }, [messages]);
  const onRegenerate = lastQuestion && !running ? () => void handleSend(lastQuestion, []).catch(() => undefined) : undefined;

  const [filesOpen, setFilesOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [step, setStep] = useState<ToolCall | null>(null);
  const [subRun, setSubRun] = useState<{ run: SubagentRun; subId?: string; root: RunState; live: boolean } | null>(null);
  const reopenFiles = useRef(false);
  useFocusEffect(
    useCallback(() => {
      if (reopenFiles.current) {
        reopenFiles.current = false;
        setFilesOpen(true);
      }
    }, []),
  );
  const openFile = useCallback(
    (path: string, fromSheet = false) => {
      reopenFiles.current = fromSheet;
      setFilesOpen(false);
      setStep(null);
      setSubRun(null);
      router.push({ pathname: "/preview", params: { src: threadId, path } });
    },
    [router, threadId],
  );
  const ctx = useMemo<ChatCtxValue>(
    () => ({
      threadId,
      resolveFile,
      openFile: (p) => openFile(p),
      openStep: setStep,
      openSubRun: (run, subId, root) => setSubRun({ run, subId, root, live: root === liveRef.current }),
    }),
    [threadId, resolveFile, openFile],
  );

  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const nearBottom = useRef(true);
  const firstLayout = useRef(true);
  const onScroll = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
    nearBottom.current = contentSize.height - contentOffset.y - layoutMeasurement.height < 160;
  };
  const onContentSizeChange = () => {
    if (firstLayout.current || nearBottom.current) {
      scrollRef.current?.scrollToEnd({ animated: !firstLayout.current });
      if (messages.length > 0) firstLayout.current = false;
    }
  };

  const status = !running
    ? null
    : state.pendingApprovals.some((a) => a.kind === "question")
      ? { label: t("chat.waitingAnswer"), color: C.warning }
      : state.pendingApprovals.some((a) => a.kind === "takeover")
        ? { label: t("chat.waitingTakeover"), color: C.warning }
        : state.pendingApprovals.length > 0
          ? { label: t("chat.waitingConfirm"), color: C.warning }
          : state.status === "suspended"
            ? { label: t("chat.waitingSubAgents"), color: C.primary }
            : { label: t("common.running"), color: C.success };
  const deviceDown = Boolean(device) && device!.status !== "online" && device!.status !== "unknown";

  const agentName = thread?.agent_name ?? t("common.agent");
  const isCli = Boolean(modelChoice && !modelChoice.switchable);

  return (
    <ChatCtx.Provider value={ctx}>
      <View style={{ flex: 1, backgroundColor: C.surface, paddingTop: insets.top }}>
        <Header
          line
          left={<IconButton name="menu" label={t("chat.menu")} onPress={() => navigation.dispatch(DrawerActions.openDrawer())} />}
          onTitlePress={thread ? () => setMenuOpen(true) : undefined}
          title={
            <View style={{ flexDirection: "row", alignItems: "center", gap: 4, maxWidth: "100%" }}>
              <Text style={s.title} numberOfLines={1}>
                {thread ? thread.title || t("common.newChat") : t("common.loading")}
              </Text>
              {thread && <Icon name="down" size={16} color={C.ink3} />}
            </View>
          }
          subtitle={
            thread ? (
              <View style={{ flexDirection: "row", alignItems: "center", gap: 5 }}>
                <Text style={s.sub} numberOfLines={1}>
                  {agentName}
                </Text>
                {device && (
                  <>
                    <Text style={s.sub}>·</Text>
                    <View style={[s.dot, { backgroundColor: deviceDown ? C.ink4 : C.success }]} />
                    <Text style={s.sub} numberOfLines={1}>
                      {device.name}
                    </Text>
                  </>
                )}
                {status && (
                  <>
                    <Text style={s.sub}>·</Text>
                    <Text style={[s.sub, { color: status.color }]}>{status.label}</Text>
                  </>
                )}
              </View>
            ) : undefined
          }
          right={
            <>
              <IconButton name="folder" label={t("common.file")} badge={fileCount} onPress={() => setFilesOpen(true)} />
              <IconButton name="newChat" label={t("common.newChat")} onPress={() => router.navigate("/")} />
            </>
          }
        />
        {device && (
          <View style={s.devbar}>
            <Icon name="laptop" size={16} color={C.ink3} />
            <Text style={s.devName}>{device.name}</Text>
            <Text style={s.devDir} numberOfLines={1}>
              {device.project_dir}
            </Text>
            <Tag tone={deviceDown ? "default" : "success"}>{deviceDown ? t("device.offline") : t("device.online")}</Tag>
          </View>
        )}
        {device && deviceDown && running && (
          <Banner tone="warn" icon="clock">
            {t("chat.deviceLost", { name: device.name })}
          </Banner>
        )}

        <KeyboardAvoidingView behavior="padding" style={{ flex: 1 }}>
          <ScrollView
            ref={scrollRef}
            style={{ flex: 1 }}
            contentContainerStyle={s.msgs}
            onScroll={onScroll}
            scrollEventThrottle={100}
            onContentSizeChange={onContentSizeChange}
            keyboardShouldPersistTaps="handled"
          >
            {messagesQ.isPending && <Loading />}
            {messagesQ.hasNextPage && (
              <View style={{ alignItems: "center", paddingVertical: 8 }}>
                <Button small loading={messagesQ.isFetchingNextPage} onPress={() => void messagesQ.fetchNextPage()}>
                  {t("chat.loadEarlier")}
                </Button>
              </View>
            )}
            {plan.entries.map((e) =>
              e.kind === "user" ? (
                <View key={e.message.id} style={s.userRow}>
                  <Text selectable style={s.bubble}>
                    {e.text}
                  </Text>
                </View>
              ) : (
                <View key={e.message.id} style={s.ai}>
                  <Who name={agentName} avatarKey={thread?.agent_avatar_key} />
                  <AssistantTurnBody
                    message={e.message}
                    said={e.said}
                    traceEnabled={e.traceEnabled}
                    fallback={e.useLiveFallback ? live : undefined}
                    onSay={e.canRegenerate ? onSay : undefined}
                  />
                  <MessageActions
                    threadId={threadId}
                    messageId={e.feedbackMessageId}
                    text={e.blocks.join("\n\n")}
                    onRegenerate={e.canRegenerate ? onRegenerate : undefined}
                  />
                </View>
              ),
            )}
            {!sent.queued && justAsked}
            {plan.showLive && live && (
              <View style={s.ai}>
                <Who name={agentName} avatarKey={thread?.agent_avatar_key} extra={reconnecting ? <Tag tone="warning">{t("chat.reconnecting")}</Tag> : undefined} />
                {live.meta?.unsupported_tools && live.meta.unsupported_tools.length > 0 && (
                  <Text style={s.warnText}>{t("chat.unsupportedTools", { tools: live.meta.unsupported_tools.join(t("common.listSeparator")) })}</Text>
                )}
                <TurnTimeline state={live} streaming={!isStreamDone(live.status)} />
                {progress ? (
                  <ProgressLine progress={progress} />
                ) : (
                  live.status === "running" && !live.thinking.some((b) => b.active) && <Typing />
                )}
                {live.status === "suspended" && live.pendingApprovals.length === 0 && (
                  <Text style={s.note}>{t("chat.waitingSubAgentsNote")}</Text>
                )}
                <TurnEnd state={live} onSay={onSay} />
              </View>
            )}
            {sent.queued && justAsked}
            {sent.queued && (
              <View style={s.ai}>
                <Who name={agentName} avatarKey={thread?.agent_avatar_key} />
                <ProgressLine progress={sent.queued} />
              </View>
            )}
            {streamError && (
              <View style={s.err}>
                <Icon name="alert" size={18} color={C.dangerInk} />
                <Text style={{ flex: 1, color: C.dangerInk }}>{t("chat.streamFailed", { message: streamError.message })}</Text>
              </View>
            )}
          </ScrollView>

          <View style={[s.foot, { paddingBottom: insets.bottom + 8 }]}>
            {device && deviceDown && !running ? (
              <View style={s.locked}>
                <Icon name="offline" size={18} color={C.ink3} />
                <Text style={s.lockedText}>
                  <Rich>{t.rich("chat.deviceOffline", { name: device.name, text: <Text style={{ fontFamily: MONO }}>atlas-connect run</Text> })}</Rich>
                </Text>
              </View>
            ) : (
              <>
                <QueuedInputs interjection={interjection} waitsFor={waitsFor(state.pendingApprovals)} />
                <Composer
                  placeholder={running && interjectable ? t("input.placeholder") : t("chat.replyTo", { name: agentName })}
                  running={running}
                  interject={interjectable}
                  fill={fill}
                  echoed={sent.sending}
                  onSend={handleSend}
                  onCancel={() => activeRunId && cancelRun.mutate(activeRunId)}
                  note={device ? t("chat.runningOn", { name: device.name }) : undefined}
                  toolbar={
                    <>
                      {approval && (
                        <ModePill
                          value={pickedMode ?? (approval.mode as ApprovalMode)}
                          allowed={approval.allowed_modes as ApprovalMode[]}
                          onChange={setPickedMode}
                          disabled={running}
                        />
                      )}
                      {modelChoice && !isCli && thread && (
                        <ModelPill
                          agentId={thread.agent_id}
                          value={pickedModel ?? modelChoice.model}
                          defaultModel={modelChoice.default_model}
                          onChange={setPickedModel}
                          disabled={running}
                        />
                      )}
                    </>
                  }
                />
              </>
            )}
          </View>
        </KeyboardAvoidingView>
      </View>

      {thread && (
        <FilesSheet
          open={filesOpen}
          onClose={() => setFilesOpen(false)}
          thread={thread}
          running={running}
          onOpenFile={(p) => openFile(p, true)}
          onOpenWorkspace={() => {
            setFilesOpen(false);
            router.push({ pathname: "/folder", params: { dir: thread.workspace_dir } });
          }}
        />
      )}
      <StepSheet call={step} onClose={() => setStep(null)} />
      {thread && <ThreadMenu open={menuOpen} onClose={() => setMenuOpen(false)} thread={thread} usage={state.contextUsage} />}
      {subRun && (
        <SubRunPage
          runId={subRun.run.runId}
          fallbackRun={subRun.run}
          subId={subRun.subId}
          root={subRun.live && live ? live : subRun.root}
          onClose={() => setSubRun(null)}
        />
      )}
    </ChatCtx.Provider>
  );
}

function Who({ name, avatarKey, extra }: { name: string; avatarKey?: string; extra?: ReactNode }) {
  return (
    <View style={s.who}>
      <Avatar name={name} avatarKey={avatarKey} size={22} />
      <Text style={s.whoName}>{name}</Text>
      {extra}
    </View>
  );
}

function Typing() {
  return (
    <View style={{ flexDirection: "row", gap: 4, paddingVertical: 6 }}>
      {[0, 1, 2].map((i) => (
        <View key={i} style={[s.typingDot, { opacity: 0.35 + i * 0.2 }]} />
      ))}
    </View>
  );
}

function ThreadMenu({
  open,
  onClose,
  thread,
  usage,
}: {
  open: boolean;
  onClose: () => void;
  thread: Thread;
  usage?: RunState["contextUsage"];
}) {
  const router = useRouter();
  const toast = useToast();
  const rename = useRenameThread(thread.id);
  const del = useDeleteThread();
  const [mode, setMode] = useState<"menu" | "rename" | "delete">("menu");
  const [title, setTitle] = useState(thread.title);
  useEffect(() => {
    if (open) {
      setMode("menu");
      setTitle(thread.title);
    }
  }, [open, thread.title]);
  const pct = usage && usage.effective_window > 0 ? Math.min(100, Math.round((usage.tokens / usage.effective_window) * 100)) : null;

  if (mode === "rename") {
    return (
      <Sheet
        open={open}
        onClose={onClose}
        title={t("common.rename")}
        footer={
          <View style={s.sheetBtns}>
            <Button style={{ flex: 1 }} onPress={onClose}>
              {t("common.cancel")}
            </Button>
            <Button
              kind="primary"
              style={{ flex: 1 }}
              loading={rename.isPending}
              disabled={!title.trim()}
              onPress={() =>
                rename.mutate(title.trim(), {
                  onSuccess: () => {
                    toast(t("common.saved"));
                    onClose();
                  },
                  onError: (e) => toast((e as Error).message),
                })
              }
            >
              {t("common.save")}
            </Button>
          </View>
        }
      >
        <View style={{ paddingHorizontal: 20 }}>
          <TextInput style={s.input} value={title} onChangeText={setTitle} autoFocus maxLength={200} />
        </View>
      </Sheet>
    );
  }
  if (mode === "delete") {
    return (
      <Sheet
        open={open}
        onClose={onClose}
        title={t("chat.confirmDelete")}
        footer={
          <View style={s.sheetBtns}>
            <Button style={{ flex: 1 }} onPress={onClose}>
              {t("common.cancel")}
            </Button>
            <Button
              kind="solidDanger"
              style={{ flex: 1 }}
              loading={del.isPending}
              onPress={() =>
                del.mutate(thread.id, {
                  onSuccess: () => {
                    onClose();
                    toast(t("chat.deleted"));
                    router.navigate("/");
                  },
                  onError: (e) => toast((e as Error).message),
                })
              }
            >
              {t("common.delete")}
            </Button>
          </View>
        }
      >
        <Text style={{ paddingHorizontal: 20, color: C.ink3, fontSize: F.md, lineHeight: 21 }}>
          {t("chat.deleteWarning")}
        </Text>
      </Sheet>
    );
  }
  return (
    <Sheet open={open} onClose={onClose} title={thread.title || t("common.newChat")} subtitle={thread.agent_name}>
      <View style={{ paddingHorizontal: 12, paddingBottom: 8 }}>
        <SheetRow icon="pencil" title={t("common.rename")} onPress={() => setMode("rename")} />
        <SheetRow
          icon="gauge"
          title={t("chat.contextUsage")}
          sub={
            pct !== null && usage ? (
              <View>
                <Text style={s.rowSub}>{t("chat.contextUsageOf", { percent: pct, used: compactNumber(usage.tokens), limit: compactNumber(usage.effective_window) })}</Text>
                <View style={s.bar}>
                  <View style={[s.barFill, { width: `${pct}%` }]} />
                </View>
              </View>
            ) : (
              t("chat.contextAfterFirst")
            )
          }
        />
        {!thread.device && (
          <SheetRow
            icon="folder"
            title={t("chat.workingDirectory")}
            sub={<Text style={[s.rowSub, { fontFamily: MONO }]} numberOfLines={1}>{thread.workspace_dir}</Text>}
            right={<Icon name="right" size={18} color={C.ink4} />}
            onPress={() => {
              onClose();
              router.push({ pathname: "/folder", params: { dir: thread.workspace_dir } });
            }}
          />
        )}
        <SheetRow icon="trash" title={t("chat.delete")} danger onPress={() => setMode("delete")} />
      </View>
    </Sheet>
  );
}

function SubRunPage({
  runId,
  fallbackRun,
  subId,
  root,
  onClose,
}: {
  runId: string;
  fallbackRun: SubagentRun;
  subId?: string;
  root: RunState;
  onClose: () => void;
}) {
  const insets = useSafeAreaInsets();
  const run = findSubagent(root, runId) ?? fallbackRun;
  const sub = subId ? root.subRuns[subId] : undefined;
  const statusText = run.status === "ok" ? t("subAgent.doneIn", { duration: durationMs(run.durationMs) }) : subStatusOf(run).label;
  return (
    <Modal visible animationType="slide" onRequestClose={onClose} statusBarTranslucent navigationBarTranslucent>
      <SafeAreaView style={{ flex: 1, backgroundColor: C.surface }} edges={["top"]}>
        <Header
          line
          left={<IconButton name="back" label={t("common.back")} onPress={onClose} />}
          title={t("subAgent.processOf", { name: run.name })}
          subtitle={t("subAgent.withStatus", { status: statusText })}
        />
        <ScrollView contentContainerStyle={[s.msgs, { paddingBottom: insets.bottom + 24 }]}>
          {run.task ? (
            <View style={s.card}>
              <Text style={s.cardLabel}>{t("subAgent.delegate")}</Text>
              <Text selectable style={s.cardText}>
                {run.task}
              </Text>
            </View>
          ) : null}
          {sub ? (
            <View style={s.ai}>
              <Who name={run.name} />
              <TurnTimeline state={sub} root={root} streaming={!isStreamDone(sub.status)} />
              {sub.status === "running" && <Typing />}
              <TurnEnd state={sub} />
            </View>
          ) : (
            <Text style={s.note}>{t("subAgent.processGone")}</Text>
          )}
          {run.result ? (
            <View style={s.card}>
              <Text style={s.cardLabel}>{t("subAgent.returned")}</Text>
              <Text selectable style={s.cardText}>
                {run.result}
              </Text>
            </View>
          ) : null}
          <Text style={[s.note, { textAlign: "center" }]}>{t("subAgent.viewOnly")}</Text>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

const s = StyleSheet.create({
  title: { fontSize: F.title, fontWeight: "700", color: C.ink, flexShrink: 1 },
  sub: { fontSize: F.xs, color: C.ink3 },
  dot: { width: 6, height: 6, borderRadius: 3 },
  devbar: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 16,
    paddingVertical: 8,
    backgroundColor: C.surface2,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: C.line,
  },
  devName: { fontSize: 12.5, color: C.ink2, fontWeight: "600" },
  devDir: { flex: 1, fontFamily: MONO, fontSize: 11.5, color: C.ink3 },
  msgs: { paddingHorizontal: 16, paddingTop: 12, paddingBottom: 16 },
  userRow: { alignItems: "flex-end", marginTop: 4, marginBottom: 20 },
  bubble: {
    backgroundColor: C.bubble,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 20,
    borderBottomRightRadius: 6,
    maxWidth: "86%",
    fontSize: F.body,
    lineHeight: 23,
    color: C.ink,
  },
  ai: { marginBottom: 18 },
  who: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 8 },
  whoName: { fontSize: F.sm, fontWeight: "600", color: C.ink2 },
  warnText: { fontSize: F.sm, color: C.warningInk, marginBottom: 10 },
  note: { fontSize: F.sm, color: C.ink3, marginVertical: 8 },
  err: { flexDirection: "row", gap: 10, backgroundColor: C.dangerWeak, borderRadius: 14, padding: 12, marginBottom: 12 },
  typingDot: { width: 7, height: 7, borderRadius: 4, backgroundColor: C.ink4 },
  foot: { paddingHorizontal: 12, paddingTop: 6, backgroundColor: C.surface },
  locked: {
    flexDirection: "row",
    gap: 10,
    borderWidth: 1,
    borderStyle: "dashed",
    borderColor: C.line,
    borderRadius: 16,
    padding: 12,
    backgroundColor: C.surface2,
  },
  lockedText: { flex: 1, fontSize: 13.5, color: C.ink3, lineHeight: 20 },
  sheetBtns: { flexDirection: "row", gap: 8, paddingHorizontal: 16, paddingTop: 8 },
  input: { height: 46, borderWidth: 1, borderColor: C.line, borderRadius: 12, paddingHorizontal: 12, fontSize: F.input, color: C.ink },
  rowSub: { fontSize: 12.5, color: C.ink3, lineHeight: 18 },
  bar: { height: 6, borderRadius: 3, backgroundColor: C.line, overflow: "hidden", marginTop: 8 },
  barFill: { height: 6, borderRadius: 3, backgroundColor: C.primary },
  card: { borderWidth: 1, borderColor: C.line, borderRadius: 16, padding: 14, marginBottom: 12 },
  cardLabel: { fontSize: F.xs, color: C.ink3, marginBottom: 4 },
  cardText: { fontSize: F.md, color: C.ink, lineHeight: 21 },
});
