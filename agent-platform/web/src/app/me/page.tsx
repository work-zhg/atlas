"use client";

/** 个性化：记忆 + 自定义指令 + 我的登录 + 我的凭据（内容都是「智能体怎么对待我、能用我的什么」） */
import { Tabs } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import pageStyles from "@/features/agents/agents.module.css";
import { SshKeysPanel } from "@/features/credentials/SshKeysPanel";
import { BrowserLogins } from "@/features/me/BrowserLogins";
import { InstructionEditor } from "@/features/me/InstructionEditor";
import { MemoryPage } from "@/features/memory/MemoryPage";

function Personalize() {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab =
    asked === "instructions" || asked === "logins" || asked === "credentials" ? asked : "memory";
  return (
    <div className={pageStyles.page}>
      <header className={pageStyles.head}>
        <div className={pageStyles.titleRow}>
          <h1 className={pageStyles.title}>个性化</h1>
        </div>
      </header>
      <div className={pageStyles.body}>
        <Tabs
          activeKey={tab}
          onChange={(k) => router.replace(k === "memory" ? "/me" : `/me?tab=${k}`)}
          items={[
            { key: "memory", label: "记忆", children: <MemoryPage embedded /> },
            {
              key: "instructions",
              label: "自定义指令",
              children: (
                <div style={{ maxWidth: 760 }}>
                  <p style={{ margin: "0 0 10px", fontWeight: 600, color: "var(--fg-2)" }}>
                    希望智能体了解你哪些情况、怎样回答？
                  </p>
                  <InstructionEditor
                    scope="me"
                    placeholder="例如：我是后端工程师，主要用 Python；回答尽量简洁，先给结论；代码注释用中文。"
                    hint="对你的所有对话生效"
                  />
                </div>
              ),
            },
            // 浏览器的登录态（c4-model/agent/browser/design-browser.html）
            { key: "logins", label: "我的登录", children: <BrowserLogins /> },
            // 我的凭据（c4-model/agent/credentials/design-credentials.html）：首期只有 SSH 密钥
            {
              key: "credentials",
              label: "我的凭据",
              children: (
                <SshKeysPanel
                  scope={{ kind: "me" }}
                  intro={
                    <p style={{ margin: "0 0 10px", color: "var(--fg-2)" }}>
                      SSH 密钥：平台替你生成一对，公钥由你加到 GitLab，私钥加密保存在平台。每轮对话开始时，
                      启用的私钥会放进你的智能体沙箱（以你的权限运行的智能体共用这个沙箱），它就能直接用 SSH
                      拉代码。本机 Claude Code 用你电脑自己的 ssh，不用这里的。
                    </p>
                  }
                />
              ),
            },
          ]}
        />
      </div>
    </div>
  );
}

export default function Page() {
  return (
    <Suspense>
      <Personalize />
    </Suspense>
  );
}
