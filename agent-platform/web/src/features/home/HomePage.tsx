"use client";

/**
 * 智能平台首页（同 ChatGPT / Claude）：一个输入框，发出第一句话就新建对话并跳过去。
 *
 * ★ 默认用租户设置里的默认智能体；?agent=<id>（智能体列表点「对话」）或输入框里临时换。
 *   都没有时退回第一个能用的智能体；一个都没有就告诉用户去哪里建 —— 租户管理员看到新租户引导。
 * ★ 添加的文件在会话建好之后再上传（会话之前没有工作区），消息里附上它们的路径。
 * ★ 工作目录（原生、会话 Pod 里的 CLI）：输入框里选（DirPicker），默认 workspace —— 没选目录的
 *   对话都在它里面；也可以选工作空间里已有的目录。选的结果放在 ?dir=<目录>（工作空间里文件夹上的
 *   「新建对话」也带它进来）。建对话时定下、之后不能换。
 * ★ 本机 CLI 智能体：输入框里选电脑和项目目录（DevicePickers），建对话时定下、之后不能换。
 */
import { ErrorBox, errorText } from "@atlas/ui";
import { App as AntdApp, Button, Result, Skeleton } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { useAgent, useAgents, useDefaultAgent } from "@/api/agents";
import { SETTINGS_MANAGE } from "@/api/tenant-settings";
import { uploadThreadFile, useCreateThread, withAttachments } from "@/api/threads";
import type { ApprovalMode } from "@/lib/events";
import { can, useMe } from "@/lib/session";
import { resolveModel, selectableModels, useAgentModels } from "@atlas/chat-ui/src/api/models";
import { useSendMessage } from "@atlas/chat-ui/src/api/runs";
import { Composer } from "@atlas/chat-ui/src/chat/Composer";
import { ModelPicker } from "@atlas/chat-ui/src/chat/ModelPicker";
import { ModePicker } from "@atlas/chat-ui/src/chat/ModePicker";
import { newIdempotencyKey } from "@atlas/chat-ui/src/lib/id";

import { SetupGuide } from "@/features/settings/SetupGuide";
import { DirHint, DirPicker } from "@/features/workspace/DirPicker";

import { AgentPicker } from "./AgentPicker";
import { type DevicePick, DeviceHint, DevicePickers } from "./DevicePickers";
import styles from "./home.module.css";

function greeting(): string {
  const h = new Date().getHours();
  return h < 6 ? "夜深了" : h < 11 ? "早上好" : h < 14 ? "中午好" : h < 18 ? "下午好" : "晚上好";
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
  const [fill, setFill] = useState<{ text: string; seq: number }>();
  const [devicePick, setDevicePick] = useState<DevicePick>({});

  const dir = params.get("dir") ?? "";
  // 只改地址栏、不走路由跳转：输入框里已经打的字不丢（Next 会把 replaceState 同步给 useSearchParams）。
  // ★ 路径沿用当前的：replaceState 不会像 router 那样补 basePath（部署在 /atlas 下）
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
  // spec 在接口里是自由 dict：只取这里要的几项（CLI 智能体没有审批模式，权限由 CLI 自己管；
  // 模型在拉起 CLI 时就定了，对话里不能换）
  const spec = agentQ.data?.spec as
    | {
        kind?: string;
        model?: { model: string };
        cli?: { cli_type: string; placement?: string; default_project_dir?: string; model_source?: string };
        approval?: { default_mode: ApprovalMode; allowed_modes: ApprovalMode[] };
        suggested_questions?: string[];
      }
    | undefined;
  const isCli = spec?.kind === "cli";
  // 本机 CLI：跑在使用者自己的电脑上（agent-platform/doc/design/device-cli-design.html §2.3）
  const deviceCli = isCli && spec?.cli?.placement === "device" ? spec.cli : undefined;
  const approval = isCli ? undefined : spec?.approval;
  const modelsQ = useAgentModels(agentId, Boolean(spec) && !isCli);
  const listedModels = selectableModels(modelsQ.data);
  // 智能体配置的模型此刻用不了：换成第一个能用的，发出去时显式带上
  const resolved = spec?.model && !isCli ? resolveModel(model, spec.model.model, listedModels) : undefined;
  const sendModel = model ?? (resolved?.replaced ? resolved.model : null);

  const send = async (text: string, files: File[]) => {
    if (!agentId) return;
    if (deviceCli && !devicePick.deviceId) {
      message.warning("没有可用的电脑：先在「我的设备」里配对，并在电脑上启动连接器");
      throw new Error("no device");
    }
    try {
      const thread = await createThread.mutateAsync({
        agent_id: agentId,
        title: "",
        // 本机 CLI 的目录在电脑上（project_dir），不用工作空间的目录
        workspace_dir: deviceCli ? undefined : dir || undefined,
        ...(deviceCli ? { device_id: devicePick.deviceId, project_dir: devicePick.dir } : {}),
      });
      const paths = await Promise.all(files.map((f) => uploadThreadFile(thread.id, f)));
      await sendMessage.mutateAsync({
        threadId: thread.id,
        content: [{ type: "text", text: withAttachments(text, paths) }],
        idempotencyKey: newIdempotencyKey(),
        approvalMode: mode ?? undefined,
        model: sendModel ?? undefined,
      });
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
            title="还没有可以对话的智能体"
            subTitle="创建一个智能体，或者请管理员设置默认智能体。"
            extra={
              <Button type="primary" onClick={() => router.push("/agents")}>
                去创建
              </Button>
            }
          />
        )}
      </div>
    );
  }

  return (
    <div className={styles.hero}>
      <h1 className={styles.title}>
        {greeting()}，{me?.name ?? ""}
      </h1>
      <div className={styles.box}>
        <Composer
          bare
          size="large"
          autoFocus
          running={false}
          acceptFiles
          placeholder={dir && !deviceCli ? "想让智能体用这个目录里的文件做什么？" : "有什么可以帮你？"}
          fill={fill}
          onSend={send}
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
                // 会读写工作目录的智能体才有「在哪个文件夹里工作」（后端按工具注册表算 uses_workspace）
                spec && agent?.uses_workspace && <DirPicker value={dir} onChange={pickDir} />
              )}
              {/* 本机登录的 CLI 用电脑上自己的账号：没有平台的模型可显示 */}
              {spec?.model && deviceCli?.model_source !== "local_login" && (
                <ModelPicker
                  value={resolved?.model ?? spec.model.model}
                  defaultModel={spec.model.model}
                  models={listedModels}
                  replaced={resolved?.replaced}
                  onChange={setModel}
                  locked={isCli ? "CLI 智能体不能在对话里换模型，请到智能体配置里修改" : undefined}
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
      {/* 智能体配的推荐问题：点一下填进输入框，不直接发 */}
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
  );
}
