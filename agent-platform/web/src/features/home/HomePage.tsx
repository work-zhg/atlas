"use client";

import { ErrorBox, errorText } from "@atlas/ui";
import { App as AntdApp, Button, Result, Skeleton } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { useAgent, useAgents, useDefaultAgent } from "@/api/agents";
import { SETTINGS_MANAGE } from "@/api/tenant-settings";
import { uploadThreadFile, useCreateThread, withAttachments } from "@/api/threads";
import type { ApprovalMode } from "@/lib/events";
import { can, useMe } from "@/lib/session";
import { resolveModel, selectableModels, useAgentModels } from "@atlas/chat-ui/src/api/models";
import { useSendMessage } from "@atlas/chat-ui/src/api/runs";
import { Composer, type ComposerFill } from "@atlas/chat-ui/src/chat/Composer";
import { ModelPicker } from "@atlas/chat-ui/src/chat/ModelPicker";
import { ModePicker } from "@atlas/chat-ui/src/chat/ModePicker";
import { newIdempotencyKey } from "@atlas/chat-ui/src/lib/id";
import { ChatContext } from "@atlas/chat-ui/src/references/chat";
import { sourcesFor } from "@atlas/chat-ui/src/references/source";
import { SourceButton } from "@atlas/chat-ui/src/references/SourceButton";
import { useBroughtDraft, useReferences, useRefsFromPages } from "@atlas/chat-ui/src/references/useReferences";
import { chatBegan, type ChatRef, NEW_CHAT } from "@atlas/web-core";

import { SetupGuide } from "@/features/settings/SetupGuide";
import { DirHint, DirPicker } from "@/features/workspace/DirPicker";

import { AgentPicker } from "./AgentPicker";
import { type DevicePick, DeviceHint, DevicePickers } from "./DevicePickers";
import styles from "./home.module.css";

function greeting(): string {
  const h = new Date().getHours();
  return h < 6 ? t("greeting.lateNight") : h < 11 ? t("greeting.morning") : h < 14 ? t("greeting.noon") : h < 18 ? t("greeting.afternoon") : t("greeting.evening");
}

export function HomePage() {
  const router = useRouter();
  const params = useSearchParams();
  const { message } = AntdApp.useApp();
  const { data: me } = useMe();
  const defaultQ = useDefaultAgent();
  const agentsQ = useAgents({ status: "enabled" });
  const createThread = useCreateThread();
  const sendMessage = useSendMessage();

  const [picked, setPicked] = useState<string>();
  const [mode, setMode] = useState<ApprovalMode | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const [fill, setFill] = useState<ComposerFill>();
  const [devicePick, setDevicePick] = useState<DevicePick>({});

  const draftKey = me ? `home:${me.id}` : undefined;
  const [chat] = useState(() => NEW_CHAT + newIdempotencyKey());
  const references = useReferences(draftKey);
  useRefsFromPages(chat, references.add);
  useBroughtDraft(({ refs, text }) => {
    references.replace(refs);
    setFill({ text, seq: Date.now() });
  });

  const dir = params.get("dir") ?? "";
  const pickDir = (next: string) => {
    const sp = new URLSearchParams(params.toString());
    if (next) sp.set("dir", next);
    else sp.delete("dir");
    const qs = sp.toString();
    window.history.replaceState(null, "", window.location.pathname + (qs ? `?${qs}` : ""));
  };

  const agents = agentsQ.data?.data ?? [];
  const defaultId = defaultQ.data?.id;
  const agentId = picked ?? params.get("agent") ?? defaultId ?? agents[0]?.id;
  const agentQ = useAgent(agentId);
  const agent = agents.find((a) => a.id === agentId) ?? agentQ.data;
  const spec = agentQ.data?.spec as
    | {
        kind?: string;
        model?: { model: string };
        cli?: { cli_type: string; placement?: string; default_project_dir?: string; model_source?: string };
        approval?: { default_mode: ApprovalMode; allowed_modes: ApprovalMode[] };
        suggested_questions?: string[];
        skills?: { slug: string }[];
      }
    | undefined;
  const isCli = spec?.kind === "cli";
  const deviceCli = isCli && spec?.cli?.placement === "device" ? spec.cli : undefined;
  const approval = isCli ? undefined : spec?.approval;
  const modelsQ = useAgentModels(agentId, Boolean(spec));
  const listedModels = selectableModels(modelsQ.data);
  const resolved = spec?.model && !isCli ? resolveModel(model, spec.model.model, listedModels) : undefined;
  const sendModel = model ?? (resolved?.replaced ? resolved.model : null);

  const skills = spec?.skills;
  const sources = useMemo(() => sourcesFor((skills ?? []).map((s) => s.slug)), [skills]);
  const actsAs = agent?.auth_subject === "agent" ? (agent.digital_employee_uid ?? undefined) : undefined;

  const send = async (text: string, files: File[], refs: ChatRef[]) => {
    if (!agentId) return;
    if (deviceCli && !devicePick.deviceId) {
      message.warning(t("home.noComputer"));
      throw new Error("no device");
    }
    try {
      const thread = await createThread.mutateAsync({
        agent_id: agentId,
        title: "",
        workspace_dir: deviceCli ? undefined : dir || undefined,
        ...(deviceCli ? { device_id: devicePick.deviceId, project_dir: devicePick.dir } : {}),
      });
      const paths = await Promise.all(files.map((f) => uploadThreadFile(thread.id, f)));
      await sendMessage.mutateAsync({
        threadId: thread.id,
        content: [{ type: "text", text: withAttachments(text, paths) }],
        references: refs,
        idempotencyKey: newIdempotencyKey(),
        approvalMode: mode ?? undefined,
        model: sendModel ?? undefined,
      });
      chatBegan(chat, thread.id);
      router.push(`/chat/${thread.id}`);
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  };

  if (defaultQ.isPending || agentsQ.isPending) {
    return (
      <div className={styles.hero}>
        <Skeleton active style={{ maxWidth: 640 }} />
      </div>
    );
  }

  const failedQ = [defaultQ, agentsQ].find((q) => q.isLoadingError);
  if (!agentId && failedQ) {
    return (
      <div className={styles.hero}>
        <ErrorBox error={failedQ.error} onRetry={() => void Promise.all([defaultQ.refetch(), agentsQ.refetch()])} />
      </div>
    );
  }

  if (!agentId) {
    return (
      <div className={styles.hero}>
        {can(me, SETTINGS_MANAGE) ? (
          <SetupGuide />
        ) : (
          <Result
            status="info"
            title={t("home.noAgents")}
            subTitle={t("home.noAgentsHint")}
            extra={
              <Button type="primary" onClick={() => router.push("/agents")}>
                {t("home.goCreate")}
              </Button>
            }
          />
        )}
      </div>
    );
  }

  return (
    <ChatContext.Provider value={chat}>
    <div className={styles.hero}>
      {sources.length > 0 && (
        <div className={styles.corner}>
          {sources.map((source) => (
            <SourceButton key={source.system} source={source} references={references} actsAs={actsAs} />
          ))}
        </div>
      )}
      <h1 className={styles.title}>
        {t("home.greeting", { greeting: greeting(), name: me?.name ?? "" })}
      </h1>
      <div className={styles.box}>
        <Composer
          bare
          size="large"
          autoFocus
          running={false}
          acceptFiles
          placeholder={dir && !deviceCli ? t("home.promptWithDirectory") : t("home.prompt")}
          fill={fill}
          sources={sources}
          references={references}
          onSend={send}
          draftKey={draftKey}
          toolbar={
            <>
              <AgentPicker
                agents={agents}
                value={agent}
                defaultId={defaultId}
                onChange={(id) => {
                  setPicked(id);
                  setMode(null);
                  setModel(null);
                  setDevicePick({});
                }}
              />
              {deviceCli ? (
                <DevicePickers
                  cliType={deviceCli.cli_type}
                  defaultProjectDir={deviceCli.default_project_dir ?? ""}
                  value={devicePick}
                  onChange={setDevicePick}
                />
              ) : (
                spec && agent?.uses_workspace && <DirPicker value={dir} onChange={pickDir} />
              )}
              {spec?.model && deviceCli?.model_source !== "local_login" && (
                <ModelPicker
                  value={resolved?.model ?? spec.model.model}
                  defaultModel={spec.model.model}
                  models={isCli ? (modelsQ.data?.data ?? []) : listedModels}
                  replaced={resolved?.replaced}
                  onChange={setModel}
                  loading={modelsQ.isPending && modelsQ.isFetching}
                  locked={isCli ? t("home.cliModelLocked") : undefined}
                />
              )}
              {approval && (
                <ModePicker
                  value={mode ?? approval.default_mode}
                  allowed={approval.allowed_modes}
                  onChange={setMode}
                />
              )}
            </>
          }
        />
        {dir && !deviceCli && (
          <div style={{ marginTop: 10, paddingLeft: 6 }}>
            <DirHint dir={dir} />
          </div>
        )}
        {deviceCli && (
          <div style={{ marginTop: 10, paddingLeft: 6 }}>
            <DeviceHint cliType={deviceCli.cli_type} pick={devicePick} />
          </div>
        )}
      </div>
      {!!spec?.suggested_questions?.length && (
        <div className={styles.quick}>
          {spec.suggested_questions.map((q) => (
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
      )}
    </div>
    </ChatContext.Provider>
  );
}
