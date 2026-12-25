"use client";

import { PageHead } from "@atlas/ui";
import { Card } from "antd";

import { SETTINGS_MANAGE } from "@/api/tenant-settings";
import { PageFrame } from "@/components/PageFrame";
import { InstructionEditor } from "@/features/me/InstructionEditor";
import { CapacityCard } from "@/features/settings/CapacityCard";
import { DefaultAgentCard } from "@/features/settings/DefaultAgentCard";
import { ServiceModelsCard } from "@/features/settings/ServiceModelsCard";
import { can, useMe } from "@/lib/session";

export default function Page() {
  const { data: me } = useMe();
  const canManage = can(me, SETTINGS_MANAGE);
  return (
    <PageFrame
      head={<PageHead title="企业设置" />}
      bodyStyle={{ maxWidth: 900, display: "flex", flexDirection: "column", gap: 16 }}
    >
      <CapacityCard />
      <DefaultAgentCard canManage={canManage} />
      <Card>
        <div style={{ fontWeight: 600 }}>组织指令</div>
        <div style={{ fontSize: 13, color: "var(--fg-3)", margin: "2px 0 12px" }}>
          对本企业所有人的所有对话生效，适合写合规要求和公司约定
        </div>
        <InstructionEditor
          scope="tenant"
          placeholder="例如：不要输出客户的手机号和身份证号；涉及金额的回答需注明数据来源。"
          hint="下一轮对话生效"
        />
      </Card>
      <ServiceModelsCard canManage={canManage} />
    </PageFrame>
  );
}
