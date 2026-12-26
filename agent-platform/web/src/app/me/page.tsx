"use client";

import { PageHead } from "@atlas/ui";
import { Tabs } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

import { PageFrame } from "@/components/PageFrame";
import { BrowserLogins } from "@/features/me/BrowserLogins";
import { InstructionEditor } from "@/features/me/InstructionEditor";
import { ReminderSettings } from "@/features/me/ReminderSettings";
import { MemoryPage } from "@/features/memory/MemoryPage";

function Personalize() {
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab = asked === "instructions" || asked === "logins" || asked === "reminders" ? asked : "memory";
  useEffect(() => {
    if (asked === "credentials") router.replace("/credentials");
  }, [asked, router]);
  return (
    <PageFrame head={<PageHead title="个性化" />}>
      <Tabs
        activeKey={tab}
        onChange={(k) => router.replace(k === "memory" ? "/me" : `/me?tab=${k}`)}
        items={[
          { key: "memory", label: "记忆", children: <MemoryPage /> },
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
          { key: "logins", label: "我的登录", children: <BrowserLogins /> },
          { key: "reminders", label: "通知", children: <ReminderSettings /> },
        ]}
      />
    </PageFrame>
  );
}

export default function Page() {
  return (
    <Suspense>
      <Personalize />
    </Suspense>
  );
}
