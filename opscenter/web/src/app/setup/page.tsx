"use client";

/**
 * 新租户初始化（c4-model/opscenter/design-tenant-setup.html）：各系统给新企业准备什么，一页看全。
 *
 * ★ 初始化项由各系统定义，这里只读：开通租户、注册方案里逐项勾选做不做；内容在各系统自己的运营应用里改。
 */
import { ErrorBox, opsUrl, SystemIcon } from "@atlas/ops-ui";
import { DataTable, PageHead } from "@atlas/ui";
import { Alert, Tag } from "antd";

import { useSetupItems } from "@/components/setup";
import type { SetupItem } from "@/lib/types";

/** 初始化项的内容在哪改；没列的随版本定，没有可改的 */
const WHERE: Record<string, { label: string; path: string }> = {
  default_models: { label: "模型市场里标「开通时默认添加」", path: "/market" },
  skills: { label: "新企业的技能", path: "/setup" },
  mcp_services: { label: "新企业的 MCP 服务", path: "/setup" },
  general_agent: { label: "通用助手", path: "/setup" },
};

export default function SetupPage() {
  const q = useSetupItems();
  return (
    <>
      <PageHead title="新租户初始化" sub="新企业开通时各系统给它准备好的东西。开通租户、注册方案里逐项勾选做不做；做不了的（比如没有可用的模型）跳过，不卡住开通" />
      <ErrorBox error={q.error} />
      {!!q.data?.unavailable.length && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`暂时问不到 ${q.data.unavailable.join("、")} 的初始化项`} />
      )}
      <DataTable<SetupItem>
        rowKey={(i) => `${i.system}:${i.code}`}
        loading={q.isLoading}
        dataSource={q.data?.items ?? []}
        empty="各系统都没有初始化项"
        columns={[
          {
            title: "系统",
            width: 160,
            render: (_, i) => (
              <div className="ops-row" style={{ gap: 6 }}>
                <SystemIcon code={i.system} size={20} />
                {i.system_name}
              </div>
            ),
          },
          {
            title: "初始化项",
            render: (_, i) => (
              <div>
                <b>{i.name}</b> <span className="ops-sub ops-mono">{i.code}</span>
                {i.description && <div className="ops-sub">{i.description}</div>}
              </div>
            ),
          },
          { title: "默认", width: 90, render: (_, i) => (i.default_on ? <Tag color="success">开</Tag> : <Tag>关</Tag>) },
          {
            title: "内容在哪改",
            width: 260,
            render: (_, i) => {
              const where = WHERE[i.code];
              return where ? <a href={opsUrl(i.system, where.path)}>{`${i.system_name} › ${where.label}`}</a> : <span className="ops-muted">—</span>;
            },
          },
        ]}
      />
    </>
  );
}
