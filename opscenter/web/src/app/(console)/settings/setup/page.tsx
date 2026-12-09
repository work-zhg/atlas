"use client";

/**
 * 新租户初始化（c4-model/opscenter/design-tenant-setup.html）：各系统给新企业准备什么，一页看全；
 * Atlas 通用助手的配置在这里改。
 *
 * ★ 初始化项由各系统定义，这里只读：开通租户、注册方案里逐项勾选；模型、技能的「开通时默认」
 *   在各自的市场里按模型 / 技能标。
 * ★ 通用助手的配置全平台一份（Atlas 的系统参数 setup.general_agent）：改了只影响以后建的；
 *   已经建好的是企业自己的，不跟着变。企业引导里的「一键创建通用助手」也用这一份。
 * ★ 新企业有什么只在 Atlas 的配置里定（用户 12-09 定）：要装的技能、要登记的 MCP 服务、通用助手。
 *   开通时 Atlas 按配置装技能、在 MCP 网关替企业登记服务，再建通用助手带上它们；装不上、登记不上的
 *   写进初始化结果，不卡住开通。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Form, Input, Modal, Popconfirm, Select, Space, Switch, Table, Tag, Tooltip } from "antd";
import Link from "next/link";
import { useEffect, useState } from "react";

import { ErrorBox, OBSERVER_TIP, PageHead, SystemIcon, errorText } from "@/components/common";
import { type SetupItem, useSetupItems } from "@/components/setup";
import { sys } from "@/lib/api";
import { useAccess, useSystems, withCapability } from "@/lib/session";
import type { MarketSkill } from "@/lib/types";

/** 有这个初始化项的系统（Atlas）维护新企业的技能、MCP 服务、通用助手 */
const GENERAL_AGENT = "general_agent";

/** 各项的配置在哪改 */
const WHERE: Record<string, { label: string; href: string }> = {
  default_models: { label: "模型市场里标「开通时默认添加」", href: "/settings/models" },
};

/** Atlas 的项：配置在本页下面 */
const BELOW: Record<string, string> = {
  skills: "下面的「新企业的技能」",
  mcp_services: "下面的「新企业的 MCP 服务」",
  general_agent: "下面的「通用助手」",
};

export default function SetupPage() {
  const q = useSetupItems();
  const atlas = q.data?.items.find((i) => i.code === GENERAL_AGENT)?.system;
  return (
    <>
      <PageHead title="新租户初始化" sub="新企业开通时各系统给它准备好的东西。开通租户、注册方案里逐项勾选做不做；做不了的（比如没有可用的模型）跳过，不卡住开通" />
      <ErrorBox error={q.error} />
      {!!q.data?.unavailable.length && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`暂时问不到 ${q.data.unavailable.join("、")} 的初始化项`} />
      )}
      <Card title="初始化项" style={{ marginBottom: 16 }}>
        <Table<SetupItem>
          rowKey={(i) => `${i.system}:${i.code}`}
          pagination={false}
          loading={q.isLoading}
          dataSource={q.data?.items ?? []}
          locale={{ emptyText: "各系统都没有初始化项" }}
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
                return where ? (
                  <Link href={where.href}>{where.label}</Link>
                ) : i.system === atlas && BELOW[i.code] ? (
                  <span>{BELOW[i.code]}</span>
                ) : (
                  <span className="ops-muted">—</span>
                );
              },
            },
          ]}
        />
      </Card>
      {atlas && (
        <>
          <SkillsCard system={atlas} />
          <McpServicesCard system={atlas} />
          <GeneralAgentCard system={atlas} />
        </>
      )}
    </>
  );
}

interface Template {
  name: string;
  description: string;
  avatar_key: string;
  system_prompt: string;
  tool_names: string[];
  mcp_tools: string[];
  skills: string[];
  browser: boolean;
  knowledge_all_readable: boolean;
  approval_mode: "plan" | "manual" | "auto";
  model_preference: string[];
}

interface TemplateOut {
  template: Template;
  customized: boolean;
  builtin: Template;
}

const TOOLS = [
  { value: "write_todos", label: "计划（待办清单）" },
  { value: "ask_user_question", label: "向用户提问" },
  { value: "filesystem", label: "文件" },
  { value: "bash", label: "Shell" },
  { value: "memory", label: "记忆" },
  { value: "chart", label: "图表" },
  { value: "task", label: "子智能体" },
];

const APPROVAL = [
  { value: "auto", label: "自动（危险操作才问）" },
  { value: "manual", label: "手动（每步都问）" },
  { value: "plan", label: "先规划" },
];

function GeneralAgentCard({ system }: { system: string }) {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(system));
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<Template>();
  const key = ["general-agent-template", system];
  const q = useQuery({ queryKey: key, queryFn: () => sys(system).get<TemplateOut>("/tenant-setup/general-agent") });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // 技能、MCP 工具从上面两块配置里选：新企业里只有它们
  const skillsCfg = useSetupSkills(system);
  const mcpCfg = useSetupMcp(system);
  const installed = (skillsCfg.data?.skills ?? []).map((r) => r.split("@")[0]);
  const chosen: string[] = Form.useWatch("skills", form) ?? [];
  const notInstalled = skillsCfg.data ? chosen.filter((slug) => !installed.includes(slug)) : [];
  const mcpOptions = (mcpCfg.data?.services ?? []).flatMap((svc) =>
    svc.tools.map((t) => ({ value: `mcp:${svc.name}:${t.name}`, label: `${svc.display_name || svc.name} · ${t.name}` })),
  );

  useEffect(() => {
    if (q.data) form.setFieldsValue(q.data.template);
  }, [q.data, form]);

  async function save(template: Template | null) {
    setBusy(true);
    setError(null);
    try {
      const out = await sys(system).put<TemplateOut>("/tenant-setup/general-agent", { template });
      qc.setQueryData(key, out);
      form.setFieldsValue(out.template);
      message.success(template ? "已保存：只影响以后建的通用助手" : "已恢复内置配置");
    } catch (e) {
      setError(e);
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={
        <div className="ops-row" style={{ gap: 6 }}>
          <SystemIcon code={system} size={20} />
          通用助手 {q.data && (q.data.customized ? <Tag color="processing">改过</Tag> : <Tag>内置配置</Tag>)}
        </div>
      }
      extra={<span className="ops-sub">全平台一份；企业引导里的「一键创建通用助手」也用这份</span>}
    >
      <ErrorBox error={q.error ?? error} />
      <Form<Template> form={form} layout="vertical" requiredMark={false} disabled={!admin} onFinish={(v) => void save({ ...q.data!.template, ...v })}>
        <div className="ops-cols-2">
          <Form.Item name="name" label="名称" rules={[{ required: true, message: "请输入名称" }]}>
            <Input maxLength={128} />
          </Form.Item>
          <Form.Item name="description" label="说明">
            <Input maxLength={2048} />
          </Form.Item>
        </div>
        <Form.Item name="system_prompt" label="系统提示词">
          <Input.TextArea autoSize={{ minRows: 5, maxRows: 16 }} />
        </Form.Item>
        <Form.Item name="tool_names" label="工具">
          <Checkbox.Group options={TOOLS} />
        </Form.Item>
        <Form.Item
          name="skills"
          label="技能"
          extra={
            notInstalled.length
              ? `${notInstalled.join("、")} 不在「新企业的技能」里：新企业里没有，带不上`
              : "从「新企业的技能」里选；建的时候用企业里装的最新版本，没装上的跳过。浏览器技能不用选，打开下面的「浏览器」就自动带"
          }
          validateStatus={notInstalled.length ? "warning" : undefined}
        >
          <Select
            mode="multiple"
            loading={skillsCfg.isLoading}
            placeholder="从新企业的技能里选"
            options={installed.map((slug) => ({ value: slug, label: slug }))}
          />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item
            name="mcp_tools"
            label="MCP 工具"
            extra="从「新企业的 MCP 服务」的工具里选（也可以写 mcp:服务名:工具名）；只带得上公开的服务，带不上的跳过"
          >
            <Select mode="tags" placeholder="如 mcp:serpapi:google_search" options={mcpOptions} tokenSeparators={[",", " "]} />
          </Form.Item>
          <Form.Item
            name="browser"
            label="浏览器"
            valuePropName="checked"
            extra="开了换浏览器沙箱、自动带浏览器技能（系统参数 browser.skill）；要勾 Shell，部署没开浏览器存不进去"
          >
            <Switch checkedChildren="开" unCheckedChildren="关" />
          </Form.Item>
        </div>
        <div className="ops-cols-2">
          <Form.Item name="knowledge_all_readable" label="知识库" valuePropName="checked" extra="开 = 能查使用者有权限的全部知识库">
            <Switch checkedChildren="使用者能读的全部" unCheckedChildren="不查" />
          </Form.Item>
          <Form.Item name="approval_mode" label="审批模式">
            <Select options={APPROVAL} />
          </Form.Item>
        </div>
        <Form.Item
          name="model_preference"
          label="模型偏好"
          extra="按顺序取企业里第一个可用的全员可选对话模型；偏好的都没有，取任意一个全员可选的；一个都没有就跳过。不核对存在：各企业的模型不一样"
        >
          <Select mode="tags" placeholder="如 qwen4-35b-a3b" tokenSeparators={[",", " "]} />
        </Form.Item>
        <Space>
          <Tooltip title={admin ? undefined : OBSERVER_TIP}>
            <Button type="primary" htmlType="submit" loading={busy} disabled={!admin || !q.data}>
              保存
            </Button>
          </Tooltip>
          {q.data?.customized && (
            <Button disabled={!admin || busy} onClick={() => void save(null)}>
              恢复内置配置
            </Button>
          )}
        </Space>
      </Form>
    </Card>
  );
}

// ───────────────────────────── 新企业的技能、MCP 服务（Atlas 的配置）

interface McpTool {
  name: string;
  description: string;
  effect: "read" | "write" | "destructive";
  mapping: Record<string, unknown>;
}

interface McpService {
  kind: "mcp" | "rest" | "grpc";
  name: string;
  display_name: string;
  description: string;
  visibility: "public" | "private";
  pass_identity: boolean;
  connection: Record<string, unknown>;
  credential: Record<string, unknown>;
  selected: string[];
  tools: McpTool[];
  /** 读出来时只给密钥末 4 位 */
  secret_tail?: string;
}

function useSetupSkills(system: string) {
  return useQuery({
    queryKey: ["setup-skills", system],
    queryFn: () => sys(system).get<{ skills: string[] }>("/tenant-setup/skills"),
  });
}

function useSetupMcp(system: string) {
  return useQuery({
    queryKey: ["setup-mcp-services", system],
    queryFn: () => sys(system).get<{ services: McpService[] }>("/tenant-setup/mcp-services"),
  });
}

function SkillsCard({ system }: { system: string }) {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(system));
  const qc = useQueryClient();
  const { message } = App.useApp();
  const q = useSetupSkills(system);
  const [value, setValue] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // 从技能市场选（和「技能市场」页同一份缓存）；也可以写 slug@版本 钉版本
  const { data: systems } = useSystems();
  const marketCode = withCapability(systems, "skill_market")[0]?.code;
  const market = useQuery({
    queryKey: ["market", marketCode],
    queryFn: () => sys(marketCode!).get<MarketSkill[]>("/market/skills"),
    enabled: !!marketCode,
  });
  const notInMarket = market.data ? value.filter((r) => !market.data.some((m) => m.slug === r.split("@")[0] && m.latest)) : [];

  useEffect(() => {
    if (q.data) setValue(q.data.skills);
  }, [q.data]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const out = await sys(system).put<{ skills: string[] }>("/tenant-setup/skills", { skills: value });
      qc.setQueryData(["setup-skills", system], out);
      message.success("已保存：只影响以后开通的企业");
    } catch (e) {
      setError(e);
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title={
        <div className="ops-row" style={{ gap: 6 }}>
          <SystemIcon code={system} size={20} />
          新企业的技能
        </div>
      }
      extra={<span className="ops-sub">开通时从技能市场装进新企业；装进去以后是企业自己的</span>}
      style={{ marginBottom: 16 }}
    >
      <ErrorBox error={q.error ?? error} />
      {notInMarket.length > 0 && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={`技能市场里没有（或都已下架）：${notInMarket.join("、")}，开通时装不上`} />
      )}
      <Space.Compact style={{ width: "100%" }}>
        <Select
          mode="tags"
          style={{ width: "100%" }}
          value={value}
          onChange={setValue}
          disabled={!admin}
          loading={q.isLoading || market.isLoading}
          placeholder="从技能市场选；写 slug@版本 可以钉版本"
          options={(market.data ?? []).filter((m) => m.latest).map((m) => ({ value: m.slug, label: `${m.slug}（v${m.latest}）` }))}
          tokenSeparators={[",", " "]}
        />
        <Tooltip title={admin ? undefined : OBSERVER_TIP}>
          <Button type="primary" loading={busy} disabled={!admin || !q.data} onClick={() => void save()}>
            保存
          </Button>
        </Tooltip>
      </Space.Compact>
    </Card>
  );
}

const MCP_EXAMPLE: McpService = {
  kind: "rest",
  name: "serpapi",
  display_name: "SerpApi 搜索",
  description: "用 Google 搜索网页（SerpApi）",
  visibility: "public",
  pass_identity: false,
  connection: { base_url: "https://serpapi.com", spec_url: "" },
  credential: { type: "apikey", where: "query", key: "api_key", secret: "" },
  selected: [],
  tools: [
    {
      name: "google_search",
      description: "用 Google 搜索网页，返回前几条结果的标题、链接与摘要",
      effect: "read",
      mapping: { method: "GET", path: "/search.json", params: [] },
    },
  ],
};

function McpServicesCard({ system }: { system: string }) {
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(system));
  const qc = useQueryClient();
  const { message } = App.useApp();
  const q = useSetupMcp(system);
  const services = q.data?.services ?? [];
  // 编辑中的：下标（-1 = 新加）和 JSON 文本
  const [editing, setEditing] = useState<{ index: number; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function save(next: McpService[]) {
    setBusy(true);
    setError(null);
    try {
      // 读出来的只有密钥末 4 位：不传 secret = 沿用原来的
      const body = next.map(({ secret_tail: _, ...svc }) => svc);
      const out = await sys(system).put<{ services: McpService[] }>("/tenant-setup/mcp-services", { services: body });
      qc.setQueryData(["setup-mcp-services", system], out);
      message.success("已保存：只影响以后开通的企业");
      return true;
    } catch (e) {
      setError(e);
      message.error(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!editing) return;
    let svc: McpService;
    try {
      svc = JSON.parse(editing.text) as McpService;
    } catch {
      message.error("不是合法的 JSON");
      return;
    }
    const next = editing.index < 0 ? [...services, svc] : services.map((s, i) => (i === editing.index ? svc : s));
    if (await save(next)) setEditing(null);
  }

  function edit(index: number) {
    const base = (index < 0 ? undefined : services[index]) ?? MCP_EXAMPLE;
    const { secret_tail: _, ...svc } = base;
    setEditing({ index, text: JSON.stringify(svc, null, 2) });
  }

  return (
    <Card
      title={
        <div className="ops-row" style={{ gap: 6 }}>
          <SystemIcon code={system} size={20} />
          新企业的 MCP 服务
        </div>
      }
      extra={
        <Space>
          <span className="ops-sub">开通时在 MCP 网关替新企业登记，首个管理员是所有者；企业之后可以自己改、停用</span>
          <Tooltip title={admin ? undefined : OBSERVER_TIP}>
            <Button size="small" disabled={!admin || !q.data} onClick={() => edit(-1)}>
              添加服务
            </Button>
          </Tooltip>
        </Space>
      }
      style={{ marginBottom: 16 }}
    >
      <ErrorBox error={q.error ?? error} />
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="上游密钥保存在 Atlas 的应用配置里（明文，系统参数页、配置历史里看得到），这里只显示末 4 位"
      />
      <Table<McpService>
        rowKey="name"
        size="small"
        pagination={false}
        loading={q.isLoading}
        dataSource={services}
        locale={{ emptyText: "没有配置：新企业的 MCP 网关里是空的" }}
        columns={[
          {
            title: "服务",
            render: (_, s) => (
              <div>
                <b>{s.display_name || s.name}</b> <span className="ops-sub ops-mono">{s.name}</span>
                {s.description && <div className="ops-sub">{s.description}</div>}
              </div>
            ),
          },
          { title: "接入", width: 80, render: (_, s) => <Tag>{s.kind.toUpperCase()}</Tag> },
          { title: "可见性", width: 90, render: (_, s) => (s.visibility === "public" ? <Tag color="success">公开</Tag> : <Tag>私有</Tag>) },
          { title: "工具", render: (_, s) => <span className="ops-mono">{s.tools.map((t) => t.name).join("、") || "—"}</span> },
          { title: "密钥", width: 110, render: (_, s) => <span className="ops-mono">{s.secret_tail || "—"}</span> },
          {
            title: "",
            width: 120,
            render: (_, s, i) => (
              <Space>
                <Button type="link" size="small" disabled={!admin} onClick={() => edit(i)}>
                  编辑
                </Button>
                <Popconfirm title={`不再给新企业登记 ${s.name}？`} disabled={!admin} onConfirm={() => void save(services.filter((_, j) => j !== i))}>
                  <Button type="link" size="small" danger disabled={!admin}>
                    删除
                  </Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      {editing && (
        <Modal
          open
          width={720}
          title={editing.index < 0 ? "添加 MCP 服务" : "编辑 MCP 服务"}
          okText="保存"
          confirmLoading={busy}
          onCancel={() => setEditing(null)}
          onOk={() => void submit()}
        >
          <div className="ops-sub" style={{ marginBottom: 8 }}>
            MCP 网关的登记文件格式（同 deploy/server/mcp-serpapi.yaml，写成 JSON）。credential.secret 留空 = 沿用原来的密钥；可见性设公开，通用助手才带得上
          </div>
          <Input.TextArea
            className="ops-mono"
            autoSize={{ minRows: 16, maxRows: 30 }}
            value={editing.text}
            onChange={(e) => setEditing({ ...editing, text: e.target.value })}
          />
        </Modal>
      )}
    </Card>
  );
}
