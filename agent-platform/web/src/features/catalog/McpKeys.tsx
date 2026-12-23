"use client";

/**
 * API Key（参考模型管理平台的 KeysTab）：权限挂在 Key 上。每把 Key 在用户中心有自己的主体，
 * 网关判权时以它作 X-Auth-Uid。
 *
 *   用户 Key     每人一把，只能为本人申请，给 Claude Code、Cursor 这类外部客户端用。原文只在申请、
 *                重置时显示一次。申请后马上能调公开服务；私有服务要所有者或管理员给它分配权限
 *   智能体 Key   一个智能体一把（客户端类型 Agent，编码 = 智能体 id）。Atlas 建智能体时申请、删智能体时
 *                删除；管理员可以给还没有 Key 的智能体补申请。原文不在页面上显示
 */
import { Alert, App as AntdApp, Button, Modal, Select, Tag, Typography } from "antd";
import { type ReactNode, useState } from "react";

import { useAgentSearch } from "@/api/agents";
import {
  GW_CLIENT_TYPE,
  GW_KEY_STATUS,
  type GwKey,
  type GwKeySecret,
  type GwMe,
  type GwService,
  useGwKeyActions,
  useGwKeyOptions,
  useGwKeys,
  useGwMyKey,
  useGwMyKeyActions,
  useGwServices,
} from "@/api/mcp-gateway";
import { Icon } from "@/components/Icon";
import { PageFrame } from "@/components/PageFrame";
import {
  DataTable,
  EmptyState,
  errorText,
  ListToolbar,
  PAGE_SIZE,
  PageHead,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import styles from "./catalog.module.css";
import { AssignModal, KeyScopes } from "./McpGrants";
import { GwGate } from "./McpPage";
import { FormField, fmtTime } from "./McpForms";

function KeysPage({ title, sub, action, children }: { title: string; sub?: string; action?: ReactNode; children: ReactNode }) {
  return <PageFrame head={<PageHead title={title} sub={sub} extra={action} />}>{children}</PageFrame>;
}

/** 我的 Key：每人一把，在 Claude Code、Cursor 这类工具里用。管理员在这里也能看到别人的 */
export function McpUserKeysPage() {
  return (
    <GwGate>
      {(me) => <UserKeys me={me} />}
    </GwGate>
  );
}

/** 智能体 Key：一个智能体一把，建智能体时自动申请；管理员在这里给它分配能用的服务 */
export function McpAgentKeysPage() {
  return (
    <GwGate>
      {(me) =>
        me.can_manage ? (
          <AgentKeys />
        ) : (
          <KeysPage title="智能体 Key">
            <EmptyState>只有管理员能管理智能体 Key</EmptyState>
          </KeysPage>
        )
      }
    </GwGate>
  );
}

function KeyStatusTag({ k }: { k: GwKey }) {
  const s = GW_KEY_STATUS[k.status];
  return <Tag color={s.color}>{s.label}</Tag>;
}

function KeyMasked({ k }: { k: GwKey }) {
  return (
    <code>{k.masked}</code>
  );
}

/** 外部客户端的配置示例：每个服务一个地址 */
function clientConfig(me: GwMe, names: string[], secret = "${MCP_API_KEY}"): string {
  const base = me.public_url ?? "<MCP 网关地址，请咨询管理员>";
  const servers = Object.fromEntries(
    (names.length ? names : ["<服务名>"]).map((n) => [
      n,
      { type: "http", url: `${base}/mcp/${n}`, headers: { Authorization: `Bearer ${secret}` } },
    ]),
  );
  return JSON.stringify({ mcpServers: servers }, null, 2);
}

/** 我的 Key 能用的服务：公开的（启用的）+ 授给它的 */
function usable(services: GwService[]): GwService[] {
  return services.filter((s) => s.enabled && ["public", "all", "tools"].includes(s.my.scope));
}

// ═══════════════════════════════════════════════ 用户 Key

function UserKeys({ me }: { me: GwMe }) {
  const { modal, message } = AntdApp.useApp();
  const myQ = useGwMyKey();
  const { page, pagination } = usePaging();
  const allQ = useGwKeys({ key_type: "user", limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }, me.can_manage);
  const servicesQ = useGwServices();
  const mine = useGwMyKeyActions();
  const others = useGwKeyActions();
  const [secret, setSecret] = useState<{ title: string; value: string }>();
  const [assigning, setAssigning] = useState<GwKey>();
  const own = myQ.data ?? null;
  // 能给 Key 分配权限的人：管理员，或至少是一个私有服务的所有者
  const canAssign = me.can_manage || me.owns_all || me.owned_services.length > 0;
  // 管理员看得到所有人的（后端把自己那把排在最前）；其他人只有自己的
  const rows = me.can_manage ? (allQ.data?.data ?? []) : own ? [own] : [];
  const services = usable(servicesQ.data ?? []);

  const show = (title: string) => (k: GwKeySecret) => setSecret({ title, value: k.secret });
  const fail = (e: Error) => message.error(errorText(e));
  const apply = () =>
    modal.confirm({
      title: "申请用户 Key",
      okText: "申请",
      content: "申请后马上能用公开的服务；需授权的服务要由服务负责人或管理员给这把 Key 授权。",
      onOk: () => mine.apply.mutateAsync().then(show("已申请用户 Key"), fail),
    });
  const reset = (k: GwKey) =>
    modal.confirm({
      title: "重置用户 Key",
      okText: "重置",
      content: `生成新的 Key，旧 Key ${k.masked} 立即失效，用旧 Key 的工具要换成新的。授权不变。`,
      onOk: () => mine.reset.mutateAsync().then(show("已重置用户 Key"), fail),
    });
  const block = (k: GwKey) =>
    modal.confirm({
      title: "停用 Key",
      okText: "停用",
      okButtonProps: { danger: true },
      content: "停用后用这把 Key 的调用都会失败。授权保留，可以随时启用。",
      onOk: () =>
        (k.id === own?.id ? mine.setBlocked.mutateAsync(true) : others.act.mutateAsync({ id: k.id, action: "block" })).then(
          () => message.success("已停用"),
          fail,
        ),
    });
  const unblock = (k: GwKey) =>
    (k.id === own?.id ? mine.setBlocked.mutateAsync(false) : others.act.mutateAsync({ id: k.id, action: "unblock" })).then(
      () => message.success("已启用"),
      fail,
    );
  const del = (k: GwKey) =>
    modal.confirm({
      title: "删除用户 Key",
      okText: "删除",
      okButtonProps: { danger: true },
      content: `删除 Key ${k.masked}，不可恢复，它的授权也一起失效；重新申请后要重新授权。只是临时不用，请选「停用」。`,
      onOk: () => mine.remove.mutateAsync().then(() => message.success("已删除"), fail),
    });

  return (
    <KeysPage
      title="我的 Key"
      sub="在 Claude Code、Cursor 这类工具里使用平台上的服务。公开的服务马上能用，需授权的服务由服务负责人或管理员授权"
      action={
        !own &&
        !myQ.isPending && (
          <Button type="primary" icon={<Icon name="plus" size={14} />} loading={mine.apply.isPending} onClick={apply}>
            申请用户 Key
          </Button>
        )
      }
    >
      {myQ.error && <Alert type="error" showIcon style={{ marginBottom: 12 }} message={errorText(myQ.error)} />}
      <DataTable<GwKey>
        rowKey="id"
        loading={myQ.isPending || (me.can_manage && allQ.isPending)}
        dataSource={rows}
        pagination={me.can_manage && pagination(allQ.data?.total)}
        empty={own || me.can_manage ? "还没有用户 Key" : "你还没有用户 Key，点右上角申请"}
        columns={[
          {
            title: "持有人",
            render: (_, k) => (
              <span>
                <b>{k.name}</b> {k.id === own?.id && <Tag color="blue">我</Tag>}
              </span>
            ),
          },
          { title: "Key", width: 170, render: (_, k) => <KeyMasked k={k} /> },
          { title: "私有服务权限", render: (_, k) => <KeyScopes k={k} /> },
          { title: "状态", width: 90, render: (_, k) => <KeyStatusTag k={k} /> },
          { title: "申请时间", width: 140, render: (_, k) => fmtTime(k.created_at) },
          {
            title: "操作",
            width: 170,
            render: (_, k) => {
              const isMine = k.id === own?.id;
              return (
                <RowActions
                  items={[
                    canAssign && { key: "assign", label: "分配权限", primary: true, onClick: () => setAssigning(k) },
                    isMine && { key: "reset", label: "重置", primary: true, onClick: () => reset(k) },
                    k.status === "active"
                      ? { key: "block", label: "停用", danger: true, onClick: () => block(k) }
                      : { key: "unblock", label: "启用", onClick: () => void unblock(k) },
                    isMine && { key: "delete", label: "删除", danger: true, onClick: () => del(k) },
                  ]}
                />
              );
            },
          },
        ]}
      />
      {own && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, marginTop: 16 }}>
          <div>
            <div className={styles.secTitle}>
              能用的服务
            </div>
            <DataTable<GwService>
              inset
              rowKey="name"
              loading={servicesQ.isPending}
              dataSource={services}
              empty="没有能用的服务"
              columns={[
                {
                  title: "服务",
                  render: (_, s) => (
                    <span>
                      {s.display_name} <code className={styles.muted}>{s.name}</code>
                    </span>
                  ),
                },
                {
                  title: "能用的工具",
                  render: (_, s) =>
                    s.my.scope === "tools" ? (
                      s.my.tools.map((t) => (
                        <Tag key={t} style={{ fontFamily: "var(--mono)" }}>
                          {t}
                        </Tag>
                      ))
                    ) : (
                      `全部 ${s.active_tool_count} 个`
                    ),
                },
                {
                  title: "来源",
                  width: 90,
                  render: (_, s) => ({ public: "公开", all: "服务级", tools: "工具级" })[s.my.scope as "public" | "all" | "tools"],
                },
              ]}
            />
          </div>
          <div>
            <div className={styles.secTitle}>
              在 Claude Code、Cursor 里使用
            </div>
            <pre className={styles.code}>{clientConfig(me, services.slice(0, 2).map((s) => s.name))}</pre>
            <div className={styles.muted} style={{ fontSize: 12 }}>
              每个服务一个地址，只会列出这把 Key 能用的工具。
            </div>
          </div>
        </div>
      )}
      {assigning && <AssignModal k={assigning} onClose={() => setAssigning(undefined)} />}
      {secret && (
        <Modal
          open
          width={640}
          title={secret.title}
          onCancel={() => setSecret(undefined)}
          footer={
            <Button type="primary" onClick={() => setSecret(undefined)}>
              我已保存
            </Button>
          }
        >
          {/* antd 的 copyable 在 http 下会回落到 execCommand（112 不是 HTTPS，浏览器的剪贴板接口不可用） */}
          <Typography.Paragraph copyable={{ text: secret.value }} className={styles.code} style={{ marginBottom: 0 }}>
            {secret.value}
          </Typography.Paragraph>
          <Alert type="warning" showIcon style={{ marginTop: 12 }} message="Key 只显示这一次，关闭后无法再查看；忘了可以「重置」（授权不变）。" />
          <div className={styles.secTitle}>在 Claude Code、Cursor 里使用</div>
          <pre className={styles.code}>{clientConfig(me, services.slice(0, 2).map((s) => s.name), secret.value)}</pre>
        </Modal>
      )}
    </KeysPage>
  );
}

// ═══════════════════════════════════════════════ 智能体 Key（管理员）

function AgentKeys() {
  const { modal, message } = AntdApp.useApp();
  const { act, remove } = useGwKeyActions();
  const [status, setStatus] = useState<GwKey["status"]>();
  const [keyword, setKeyword] = useState("");
  const q = useDebounced(keyword.trim(), 300);
  const { page, pagination } = usePaging(`${status ?? ""}|${q}`);
  const keysQ = useGwKeys(
    { key_type: "client", status, q, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE },
    true,
  );
  const [assigning, setAssigning] = useState<GwKey>();
  const [creating, setCreating] = useState(false);
  const title = (k: GwKey) => k.name || k.client_code || "";
  const fail = (e: Error) => message.error(errorText(e));

  const reset = (k: GwKey) =>
    modal.confirm({
      title: "重置智能体 Key",
      okText: "重置",
      content: `为「${title(k)}」生成新的 Key，旧 Key ${k.masked} 立即失效，智能体会自动换用新的。授权不变。`,
      onOk: () => act.mutateAsync({ id: k.id, action: "reset" }).then(() => message.success("已重置"), fail),
    });
  const block = (k: GwKey) =>
    modal.confirm({
      title: "停用智能体 Key",
      okText: "停用",
      okButtonProps: { danger: true },
      content: `停用后「${title(k)}」调不了任何服务。授权保留，可以随时启用。`,
      onOk: () => act.mutateAsync({ id: k.id, action: "block" }).then(() => message.success("已停用"), fail),
    });
  const del = (k: GwKey) =>
    modal.confirm({
      title: "删除智能体 Key",
      okText: "删除",
      okButtonProps: { danger: true },
      content: `删除「${title(k)}」的 Key（${k.masked}），不可恢复，授权一起失效。智能体下次运行时会重新申请一把，只能用公开的服务，需要重新授权。只是临时不用，请选「停用」。`,
      onOk: () => remove.mutateAsync(k.id).then(() => message.success("已删除"), fail),
    });

  return (
    <KeysPage
      title="智能体 Key"
      sub="每个智能体一把 Key，创建智能体时自动申请。在这里给智能体授权它能用的服务"
      action={
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
          为智能体申请 Key
        </Button>
      }
    >
      <ListToolbar>
        <SearchInput value={keyword} onChange={setKeyword} placeholder="搜索智能体" />
        <Select<GwKey["status"]>
          allowClear
          placeholder="全部状态"
          style={{ width: 130 }}
          value={status}
          onChange={setStatus}
          options={(["active", "blocked"] as const).map((value) => ({ value, label: GW_KEY_STATUS[value].label }))}
        />
      </ListToolbar>
      <DataTable<GwKey>
        rowKey="id"
        loading={keysQ.isPending}
        error={keysQ.error}
        onRetry={() => void keysQ.refetch()}
        dataSource={keysQ.data?.data ?? []}
        pagination={pagination(keysQ.data?.total)}
        empty="没有符合条件的智能体 Key"
        columns={[
          {
            title: "智能体",
            render: (_, k) => (
              <div>
                <b>{k.name}</b>
                <div className={styles.desc2} style={{ fontFamily: "var(--mono)" }}>
                  {GW_CLIENT_TYPE[k.client_type ?? ""] ?? k.client_type} · {k.client_code}
                </div>
              </div>
            ),
          },
          { title: "Key", width: 170, render: (_, k) => <KeyMasked k={k} /> },
          { title: "私有服务权限", render: (_, k) => <KeyScopes k={k} /> },
          { title: "状态", width: 90, render: (_, k) => <KeyStatusTag k={k} /> },
          { title: "申请时间", width: 140, render: (_, k) => fmtTime(k.created_at) },
          {
            title: "操作",
            width: 130,
            render: (_, k) => (
              <RowActions
                items={[
                  { key: "assign", label: "分配权限", primary: true, onClick: () => setAssigning(k) },
                  { key: "reset", label: "重置", onClick: () => reset(k) },
                  k.status === "active"
                    ? { key: "block", label: "停用", danger: true, onClick: () => block(k) }
                    : {
                        key: "unblock",
                        label: "启用",
                        onClick: () =>
                          act.mutate({ id: k.id, action: "unblock" }, { onSuccess: () => message.success("已启用"), onError: fail }),
                      },
                  { key: "delete", label: "删除", danger: true, onClick: () => del(k) },
                ]}
              />
            ),
          },
        ]}
      />
      {assigning && <AssignModal k={assigning} onClose={() => setAssigning(undefined)} />}
      {creating && (
        <NewAgentKeyModal
          onClose={() => setCreating(false)}
          onCreated={(k) => {
            setCreating(false);
            setAssigning(k);
          }}
        />
      )}
    </KeysPage>
  );
}

/** 给还没有 Key 的智能体补申请（例如接入前就建好的）。智能体在 Atlas 里按名字搜，一次给一页 */
function NewAgentKeyModal({ onClose, onCreated }: { onClose: () => void; onCreated: (k: GwKey) => void }) {
  const { message } = AntdApp.useApp();
  const { createClient } = useGwKeyActions();
  const [keyword, setKeyword] = useState("");
  const agentsQ = useAgentSearch(useDebounced(keyword.trim(), 300));
  const found = agentsQ.data ?? [];
  // 这一页里谁已经有 Key 了：一次问网关
  const takenQ = useGwKeyOptions(
    { key_type: "client", client_code: found.map((a) => a.id), limit: 200 },
    found.length > 0,
  );
  const taken = new Set((takenQ.data ?? []).map((k) => k.client_code));
  const free = takenQ.isPending && found.length ? [] : found.filter((a) => !taken.has(a.id));
  const [agent, setAgent] = useState<{ id: string; name: string }>();

  return (
    <Modal
      open
      title="为智能体申请 Key"
      okText="申请并分配权限"
      okButtonProps={{ disabled: !agent, loading: createClient.isPending }}
      onCancel={onClose}
      onOk={() =>
        agent &&
        createClient.mutate(
          { client_type: "Agent", client_code: agent.id, name: agent.name },
          {
            onSuccess: (k) => {
              message.success(`已为「${agent.name}」申请 Key`);
              onCreated(k);
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="创建智能体时会自动申请，这里给还没有 Key 的智能体补一把。"
      />
      <FormField label="智能体" hint="列表来自 Atlas；一个智能体只有一把 Key（按客户端类型 + 编码唯一）">
        <Select
          showSearch
          style={{ width: "100%" }}
          loading={agentsQ.isFetching || takenQ.isFetching}
          filterOption={false}
          onSearch={setKeyword}
          labelInValue
          value={agent && { value: agent.id, label: agent.name }}
          onChange={(v) => setAgent(free.find((a) => a.id === v.value))}
          placeholder="输入名字搜索"
          notFoundContent={agentsQ.isPending ? null : "没有找到，或者都已经有 Key 了"}
          options={free.map((a) => ({ value: a.id, label: a.name }))}
        />
      </FormField>
    </Modal>
  );
}
