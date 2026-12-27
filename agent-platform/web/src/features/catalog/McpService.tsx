"use client";

import { DataTable, errorText, Icon, ListToolbar, PageHead, RowActions } from "@atlas/ui";
import {
  Alert,
  App as AntdApp,
  Button,
  Empty,
  Input,
  Modal,
  Radio,
  Select,
  Skeleton,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { type GwGrpcMapping, RestMappingFields, annotationsOf, previewSchema, restMappingOf } from "@atlas/mcp-forms-ui";
import Link from "next/link";
import { useState, type ReactNode } from "react";

import { useMcpServer } from "@/api/catalog";
import {
  GW_EFFECT,
  type GwCredentialIn,
  type GwDiscovered,
  type GwEffect,
  type GwKeyRef,
  type GwMe,
  type GwRestMapping,
  type GwServiceDetail,
  type GwTool,
  type GwTryOut,
  type GwVisibility,
  useGwGrantActions,
  useGwGrants,
  useGwMyKey,
  useGwService,
  useGwServiceActions,
  useGwToolActions,
} from "@/api/mcp-gateway";
import { PageFrame } from "@/components/PageFrame";
import pageStyles from "@/features/agents/agents.module.css";
import { relativeTime } from "@/lib/format";
import styles from "./catalog.module.css";
import {
  type Connection,
  ConnectionFields,
  CredentialFields,
  DescriptorUpload,
  DiscoverError,
  DiscoveredTable,
  EffectTag,
  FormField,
  IdentityCheckbox,
  STREAM_LABEL,
  connectionBody,
  connectionOf,
  connectionRows,
  credentialBody,
  credentialLabel,
  credentialOf,
  defaultPicked,
} from "./McpForms";
import { KeySelect } from "./KeySelect";
import { ServiceGrants } from "./McpGrants";

const json = (v: unknown) => JSON.stringify(v, null, 2);

export function ServiceDetail({ name, me }: { name: string; me: GwMe }) {
  const { modal, message } = AntdApp.useApp();
  const detailQ = useGwService(name);
  const actions = useGwServiceActions(name);
  const [editing, setEditing] = useState(false);
  const [tab, setTab] = useState("tools");
  const d = detailQ.data;

  if (!d) {
    return (
      <PageFrame>
        {detailQ.error ? (
          <Alert type="error" showIcon message={errorText(detailQ.error)} />
        ) : (
          <Skeleton active paragraph={{ rows: 10 }} />
        )}
      </PageFrame>
    );
  }

  const disable = () =>
    modal.confirm({
      title: `停用「${d.display_name}」`,
      okText: "停用",
      okButtonProps: { danger: true },
      width: 520,
      content: (
        <>
          <p>停用后所有人和智能体都调不了它，配置智能体时也选不到。授权和工具保留，重新启用后恢复。</p>
          <UsedBy name={d.name} />
        </>
      ),
      onOk: () =>
        actions.setEnabled.mutateAsync(false).then(
          () => message.success("已停用"),
          (e: Error) => message.error(errorText(e)),
        ),
    });
  const enable = () =>
    actions.setEnabled.mutate(true, {
      onSuccess: () => message.success("已启用"),
      onError: (e) => message.error(errorText(e)),
    });

  const endpoint = me.public_url ? `${me.public_url}/mcp/${d.name}` : null;
  const items = [
    { key: "tools", label: `工具 ${d.tools.length}`, children: <ToolsTab service={d} me={me} /> },
    ...(d.can_assign ? [{ key: "grants", label: "谁能用", children: <ServiceGrants service={d} /> }] : []),
    ...(d.can_assign || d.can_manage ? [{ key: "conn", label: "连接设置", children: <ConnTab service={d} /> }] : []),
    { key: "refs", label: "在用的智能体", children: <RefsTab name={d.name} /> },
  ];

  return (
    <PageFrame
      head={
        <PageHead
          back="/mcp"
          icon={
            <span className={pageStyles.avatar} style={{ background: "#e0f2fe", color: "#0369a1" }}>
              <Icon name="plug" size={18} />
            </span>
          }
          title={d.display_name}
          tags={
            <>
              <Tag>{d.visibility === "public" ? "公开" : "需授权"}</Tag>
              {!d.enabled && <Tag>已停用</Tag>}
            </>
          }
          sub={d.description || <span style={{ fontFamily: "var(--mono)" }}>{d.name}</span>}
          extra={
            d.can_manage && (
              <>
                <RowActions
                  items={[
                    d.enabled
                      ? { key: "disable", label: "停用", danger: true, onClick: disable }
                      : { key: "enable", label: "启用", loading: actions.setEnabled.isPending, onClick: enable },
                  ]}
                />
                <Button onClick={() => setEditing(true)}>编辑</Button>
              </>
            )
          }
        />
      }
    >
      {endpoint && (
        <div className={styles.muted} style={{ fontSize: 12.5 }}>
          在 Claude Code、Cursor 里使用的地址：
          <Typography.Text copyable={{ text: endpoint }} code>
            {endpoint}
          </Typography.Text>
        </div>
      )}
      <Tabs style={{ marginTop: 4 }} activeKey={tab} onChange={setTab} items={items} />
      {editing && <EditServiceModal service={d} onClose={() => setEditing(false)} />}
    </PageFrame>
  );
}

function UsedBy({ name, tool }: { name: string; tool?: string }) {
  const q = useMcpServer(name);
  if (q.isPending) return <span className={styles.muted}>正在查哪些智能体在用…</span>;
  if (q.error) return <Alert type="warning" showIcon message={errorText(q.error, "暂时查不到哪些智能体在用：")} />;
  const refs = (q.data.referenced_by ?? []) as unknown as { agent_id: string; agent_name: string; tools: string[] }[];
  const names = [
    ...new Map(refs.filter((r) => !tool || r.tools.includes(tool)).map((r) => [r.agent_id, r.agent_name])).values(),
  ];
  if (!names.length) return <span className={styles.muted}>现在没有智能体在用它。</span>;
  return (
    <Alert
      type="warning"
      showIcon
      message={`${names.length} 个智能体在用，停用后它们用不了${tool ? "这个工具" : "这个服务"}`}
      description={names.slice(0, 10).join("、") + (names.length > 10 ? ` 等 ${names.length} 个` : "")}
    />
  );
}

const grpcMappingOf = (t: GwTool) => t.mapping as unknown as GwGrpcMapping;

function mappingCell(s: GwServiceDetail, t: GwTool) {
  if (s.kind === "rest") {
    const m = restMappingOf(t.mapping);
    return <code>{`${m.method} ${m.path}`}</code>;
  }
  if (s.kind === "grpc") {
    const m = grpcMappingOf(t);
    return (
      <span>
        <code>{m.method}</code>
        {m.stream !== "unary" && <Tag style={{ marginLeft: 4 }}>{STREAM_LABEL[m.stream]}</Tag>}
      </span>
    );
  }
  return <span className={styles.muted}>服务自带</span>;
}

function ToolStatus({ t }: { t: GwTool }) {
  if (t.status === "disabled") return <Tag>已停用</Tag>;
  if (t.issues.length)
    return (
      <Tooltip title={t.issues.join("；")}>
        <Tag color="error">定义不合规</Tag>
      </Tooltip>
    );
  return <Tag color="success">可用</Tag>;
}

function myKeyCell(s: GwServiceDetail, t: GwTool) {
  switch (s.my.scope) {
    case "public":
      return "✓ 公开";
    case "all":
      return "✓ 服务级";
    case "tools":
      return s.my.tools.includes(t.name) ? "✓ 工具级" : <span className={styles.muted}>没有授权</span>;
    case "no_key":
      return <span className={styles.muted}>还没有 Key</span>;
    default:
      return <span className={styles.muted}>没有授权</span>;
  }
}

function ToolsTab({ service: s, me }: { service: GwServiceDetail; me: GwMe }) {
  const { modal, message } = AntdApp.useApp();
  const actions = useGwServiceActions(s.name);
  const tools = useGwToolActions(s.name);
  const [viewing, setViewing] = useState<GwTool | "new">();
  const [trying, setTrying] = useState<GwTool>();
  const [rediscovering, setRediscovering] = useState(false);
  const manage = s.can_manage;
  const specUrl = typeof s.connection.spec_url === "string" ? s.connection.spec_url : "";
  const services = Array.isArray(s.connection.services) ? (s.connection.services as string[]) : [];

  const disable = (t: GwTool) =>
    modal.confirm({
      title: `停用工具 ${t.name}`,
      okText: "停用",
      okButtonProps: { danger: true },
      width: 520,
      content: (
        <>
          <p>停用后所有人和智能体都用不了这个工具；授权保留，重新启用后恢复。</p>
          <UsedBy name={s.name} tool={t.name} />
        </>
      ),
      onOk: () =>
        tools.setEnabled.mutateAsync({ tool: t.name, on: false }).then(
          () => message.success(`已停用 ${s.name} · ${t.name}`),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  const head = {
    mcp: `${relativeTime(s.fetched_at)}同步 · 服务新增的工具同步后就能用`,
    rest: `${specUrl ? `从接口文档导入：${specUrl}` : "手工填写"} · 保存后生效`,
    grpc: `${s.connection.discovery === "descriptor" ? "描述文件" : "服务端反射"}发现${services.length ? `：${services.join("、")}` : ""} · 描述、副作用可以改`,
  }[s.kind];

  return (
    <>
      {s.fetch_error && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message="最近一次拉取失败，继续用旧定义" description={s.fetch_error} />
      )}
      <ListToolbar
        extra={
          manage && (
            <>
              {s.kind === "mcp" && (
                <Button
                  icon={<Icon name="retry" size={13} />}
                  loading={actions.refresh.isPending}
                  disabled={!s.enabled}
                  onClick={() =>
                    actions.refresh.mutate(undefined, {
                      onSuccess: () => message.success("已同步工具"),
                      onError: (e) => message.error(errorText(e)),
                    })
                  }
                >
                  立即刷新
                </Button>
              )}
              {s.kind === "rest" && specUrl && <Button onClick={() => setRediscovering(true)}>重新导入</Button>}
              {s.kind === "grpc" && <Button onClick={() => setRediscovering(true)}>重新发现</Button>}
              {s.kind === "rest" && (
                <Button type="primary" icon={<Icon name="plus" size={13} />} onClick={() => setViewing("new")}>
                  添加接口
                </Button>
              )}
            </>
          )
        }
      >
        <span className={styles.muted} style={{ fontSize: 12 }}>
          {head}
        </span>
      </ListToolbar>
      <DataTable<GwTool>
        rowKey="name"
        dataSource={s.tools}
        empty="还没有工具"
        columns={[
          {
            title: "工具",
            render: (_, t) => (
              <div>
                <span className={styles.toolName}>{t.name}</span>
                <div className={styles.desc2}>{t.description}</div>
              </div>
            ),
          },
          { title: "副作用", width: 100, render: (_, t) => <EffectTag effect={t.effect} /> },
          { title: "映射到", width: 220, render: (_, t) => mappingCell(s, t) },
          { title: "状态", width: 100, render: (_, t) => <ToolStatus t={t} /> },
          { title: "我的 Key", width: 100, render: (_, t) => myKeyCell(s, t) },
          {
            title: "",
            width: 170,
            render: (_, t) => (
              <RowActions
                items={[
                  { key: "view", label: manage && s.kind !== "mcp" ? "编辑" : "查看", primary: true, onClick: () => setViewing(t) },
                  { key: "try", label: "试调", primary: true, disabled: !t.callable || !s.enabled, onClick: () => setTrying(t) },
                  manage &&
                    (t.status === "active"
                      ? { key: "disable", label: "停用", danger: true, onClick: () => disable(t) }
                      : {
                          key: "enable",
                          label: "启用",
                          onClick: () =>
                            tools.setEnabled.mutate(
                              { tool: t.name, on: true },
                              { onSuccess: () => message.success(`已启用 ${t.name}`), onError: (e) => message.error(errorText(e)) },
                            ),
                        }),
                ]}
              />
            ),
          },
        ]}
      />
      {s.removed_tools.length > 0 && (
        <p className={styles.muted} style={{ marginTop: 8 }}>
          服务已删除：<span className={styles.del}>{s.removed_tools.join("、")}</span>（用到它们的智能体会提示缺工具）
        </p>
      )}
      {viewing && <ToolModal service={s} tool={viewing === "new" ? null : viewing} onClose={() => setViewing(undefined)} />}
      {trying && <TryModal service={s} tool={trying} me={me} onClose={() => setTrying(undefined)} />}
      {rediscovering && <RediscoverModal service={s} onClose={() => setRediscovering(false)} />}
    </>
  );
}

interface SchemaProp {
  type?: string;
  description?: string;
}

function schemaParams(schema: Record<string, unknown>): { name: string; type: string; required: boolean; description: string }[] {
  const props = (schema.properties ?? {}) as Record<string, SchemaProp>;
  const required = new Set(Array.isArray(schema.required) ? (schema.required as string[]) : []);
  return Object.entries(props).map(([name, p]) => ({
    name,
    type: String(p?.type ?? "any"),
    required: required.has(name),
    description: String(p?.description ?? ""),
  }));
}

function ParamTable({ schema }: { schema: Record<string, unknown> }) {
  return (
    <DataTable
      inset
      rowKey="name"
      dataSource={schemaParams(schema)}
      empty="没有参数"
      columns={[
        { title: "参数", dataIndex: "name", render: (v: string) => <code>{v}</code> },
        { title: "类型", dataIndex: "type", width: 100, render: (v: string) => <code>{v}</code> },
        { title: "必填", dataIndex: "required", width: 60, render: (v: boolean) => (v ? "是" : "") },
        { title: "说明", dataIndex: "description" },
      ]}
    />
  );
}

function ToolModal({ service: s, tool: t, onClose }: { service: GwServiceDetail; tool: GwTool | null; onClose: () => void }) {
  const { modal, message } = AntdApp.useApp();
  const actions = useGwToolActions(s.name);
  const isNew = t === null;
  const editable = s.can_manage && s.kind !== "mcp";
  const rest = s.kind === "rest";
  const [name, setName] = useState(t?.name ?? "");
  const [description, setDescription] = useState(t?.description ?? "");
  const [effect, setEffect] = useState<GwEffect>(t?.effect ?? "read");
  const [mapping, setMapping] = useState<GwRestMapping>(restMappingOf(t?.mapping));

  const preview = {
    name: t?.name ?? (name || "<工具名>"),
    description,
    inputSchema: rest && editable ? previewSchema(mapping.params) : (t?.input_schema ?? {}),
    annotations: annotationsOf(effect),
  };

  if (!editable && t) {
    const base = String(s.connection.base_url ?? "");
    const saved = restMappingOf(t.mapping);
    return (
      <Modal open width={820} title={`${s.name} · ${t.name}`} onCancel={onClose} footer={<Button onClick={onClose}>关闭</Button>}>
        <div className={styles.kv}>
          <span>描述</span>
          <span>{t.description}</span>
        </div>
        <div className={styles.kv}>
          <span>副作用</span>
          <span>
            <EffectTag effect={t.effect} />
            {s.kind === "mcp" && <span className={styles.muted}>服务没标注只读的，按「会修改数据」处理</span>}
          </span>
        </div>
        <div className={styles.kv}>
          <span>状态</span>
          <span>
            <ToolStatus t={t} />
          </span>
        </div>
        <div className={styles.kv}>
          <span>映射到</span>
          <span>
            {s.kind === "rest" ? (
              <code>{`${saved.method} ${base}${saved.path}`}</code>
            ) : s.kind === "grpc" ? (
              <code>{`${grpcMappingOf(t).method}（${STREAM_LABEL[grpcMappingOf(t).stream]}）`}</code>
            ) : (
              <>
                <code>{String(s.connection.url ?? "")}</code> 的同名工具
              </>
            )}
          </span>
        </div>
        {t.issues.length > 0 && <Alert type="error" showIcon style={{ margin: "12px 0" }} message={t.issues.join("；")} />}
        <div className={styles.secTitle}>参数</div>
        <ParamTable schema={t.input_schema} />
        <details style={{ marginTop: 12 }}>
          <summary className={styles.muted}>模型看到的工具定义</summary>
          <pre className={styles.code}>{json({ ...preview, annotations: t.annotations ?? preview.annotations })}</pre>
        </details>
      </Modal>
    );
  }

  const save = () => {
    if (!description.trim()) {
      message.error("请填写描述");
      return;
    }
    const toolName = t?.name ?? name;
    const done = (verb: string) => () => {
      message.success(`${verb} ${toolName}`);
      onClose();
    };
    const fail = (e: Error) => message.error(errorText(e));
    if (t === null) {
      actions.add.mutate({ name, description: description.trim(), effect, mapping }, { onSuccess: done("已添加"), onError: fail });
    } else {
      actions.update.mutate(
        { tool: t.name, description: description.trim(), effect, ...(rest ? { mapping } : {}) },
        { onSuccess: done("已保存"), onError: fail },
      );
    }
  };

  const del = () =>
    t &&
    modal.confirm({
      title: `删除工具 ${t.name}`,
      okText: "删除",
      okButtonProps: { danger: true },
      content: "删除后调用方不能再用；引用它的智能体在编辑器里会提示工具已不存在。授给 Key 的工具级授权一并删除。",
      onOk: () =>
        actions.remove.mutateAsync(t.name).then(
          () => {
            message.success(`已删除 ${t.name}`);
            onClose();
          },
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <Modal
      open
      width={980}
      title={t === null ? `添加接口 · ${s.display_name}` : `编辑工具 ${t.name}`}
      onCancel={onClose}
      footer={
        <div style={{ display: "flex" }}>
          {!isNew && rest && (
            <Button danger onClick={del}>
              删除工具
            </Button>
          )}
          <span style={{ flex: 1 }} />
          <Button onClick={onClose}>取消</Button>
          <Button type="primary" loading={actions.add.isPending || actions.update.isPending} onClick={save}>
            保存
          </Button>
        </div>
      }
    >
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField
          label="工具名"
          hint={isNew ? "保存后不能修改" : "不能修改"}
        >
          <Input value={name} disabled={!isNew} onChange={(e) => setName(e.target.value.trim())} placeholder="小写字母、数字、下划线" />
        </FormField>
        <FormField label="副作用" hint="会修改数据的工具，执行前可以要求确认">
          <Select
            value={effect}
            onChange={setEffect}
            options={Object.entries(GW_EFFECT).map(([value, e]) => ({ value, label: e.label }))}
          />
        </FormField>
      </div>
      <FormField label="描述">
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="告诉模型这个工具做什么、什么时候用" />
      </FormField>
      {rest ? (
        <RestMappingFields value={mapping} onChange={setMapping} baseUrl={String(s.connection.base_url ?? "")} />
      ) : (
        t && (
          <>
            <div className={styles.secTitle}>方法</div>
            <div className={styles.kv}>
              <span>gRPC 方法</span>
              <code>{grpcMappingOf(t).method}</code>
            </div>
            <div className={styles.kv}>
              <span>流式</span>
              <span>
                {STREAM_LABEL[grpcMappingOf(t).stream]}
                {grpcMappingOf(t).stream === "server" ? " · 流里的消息合并成数组返回" : ""}
              </span>
            </div>
            <div className={styles.kv}>
              <span>请求消息</span>
              <code>{grpcMappingOf(t).request}</code>
            </div>
            <div style={{ marginTop: 12 }}>
              <ParamTable schema={t.input_schema} />
            </div>
            <div className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
              参数来自 proto 定义（按 proto3 JSON 映射）；要改参数，改 proto 后「重新发现」。
            </div>
          </>
        )
      )}
      <details style={{ marginTop: 12 }}>
        <summary className={styles.muted}>模型看到的工具定义（预览）</summary>
        <pre className={styles.code}>{json(preview)}</pre>
      </details>
    </Modal>
  );
}

function RediscoverModal({ service: s, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const actions = useGwServiceActions(s.name);
  const needsFile = s.kind === "grpc" && s.connection.discovery === "descriptor";
  const [descriptor, setDescriptor] = useState<string | null>(null);
  const [found, setFound] = useState<GwDiscovered | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const run = () =>
    actions.rediscover.mutate(descriptor, {
      onSuccess: (d) => {
        setFound(d);
        setPicked(defaultPicked(d));
      },
    });
  const title = s.kind === "rest" ? "重新导入 OpenAPI" : "重新发现方法";

  return (
    <Modal
      open
      width={880}
      title={`${title} · ${s.display_name}`}
      okText="导入选中的"
      okButtonProps={{ disabled: !picked.length, loading: actions.importTools.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.importTools.mutate(
          { selected: picked, descriptor },
          {
            onSuccess: (added) => {
              message.success(`已导入 ${added.length} 个工具`);
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <p className={styles.muted}>
        按保存的连接重新{s.kind === "rest" ? "读取接口定义" : "列出方法"}，挑出要新增的工具。已有的工具不会被改动：要改映射请编辑工具，不再需要的请停用或删除。
      </p>
      {needsFile && <DescriptorUpload value={descriptor} onChange={setDescriptor} />}
      <Button size="small" loading={actions.rediscover.isPending} disabled={needsFile && !descriptor} onClick={run}>
        {s.kind === "rest" ? "解析 OpenAPI" : "发现方法"}
      </Button>
      <DiscoverError error={actions.rediscover.error} />
      {found && (
        <div style={{ marginTop: 12 }}>
          <DiscoveredTable found={found} picked={picked} onPick={setPicked} />
        </div>
      )}
    </Modal>
  );
}

function sampleArgs(schema: Record<string, unknown>): Record<string, unknown> {
  const ex: Record<string, unknown> = { string: "示例", integer: 1, number: 1.5, boolean: true, array: [], object: {} };
  return Object.fromEntries(schemaParams(schema).filter((p) => p.required).map((p) => [p.name, ex[p.type] ?? null]));
}

function TryModal({ service: s, tool: t, me, onClose }: { service: GwServiceDetail; tool: GwTool; me: GwMe; onClose: () => void }) {
  const actions = useGwToolActions(s.name);
  const grants = useGwGrantActions(s.name);
  const grantsQ = useGwGrants(s.name, s.can_assign);
  const [granted, setGranted] = useState(false);
  const myQ = useGwMyKey();
  const [picked, setPicked] = useState<GwKeyRef>();
  const own = myQ.data?.status === "active" ? myQ.data : undefined;
  const [args, setArgs] = useState(json(sampleArgs(t.input_schema)));
  const [out, setOut] = useState<GwTryOut | { parse: ReactNode }>();
  const chosen = me.can_manage ? picked?.id : own?.id;
  const refused = !!out && !("parse" in out) && out.error?.data?.reason === "forbidden";

  const grantAndRun = () => {
    if (!chosen || !grantsQ.data) return;
    const had = grantsQ.data.keys.find((x) => x.key.id === chosen)?.tools ?? [];
    grants.set.mutate(
      { key_id: chosen, scope: "tools", tools: [...new Set([...had, t.name])] },
      {
        onSuccess: () => {
          setGranted(true);
          run();
        },
        onError: (e) => setOut({ parse: errorText(e, "没有授权成功：") }),
      },
    );
  };

  const run = () => {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(args || "{}") as Record<string, unknown>;
    } catch (e) {
      setOut({ parse: (e as Error).message });
      return;
    }
    if (!chosen) return;
    actions.call.mutate({ tool: t.name, key_id: chosen, arguments: parsed }, { onSuccess: setOut, onError: (e) => setOut({ parse: errorText(e) }) });
  };

  return (
    <Modal
      open
      width={820}
      title={`试调 ${s.name} · ${t.name}`}
      okText="调用"
      okButtonProps={{ disabled: !chosen, loading: actions.call.isPending }}
      onOk={run}
      onCancel={onClose}
      cancelText="关闭"
    >
      <FormField
        label="用哪把 Key 调用"
        hint={
          <>
            按这把 Key 的权限调用，和真实调用一样。
            {t.effect !== "read" && <b> 这个工具有副作用，会真的执行。</b>}
          </>
        }
      >
        {me.can_manage ? (
          <KeySelect value={picked} onChange={setPicked} activeOnly />
        ) : own ? (
          <span>
            我的用户 Key <code>{own.masked}</code>
          </span>
        ) : (
          <Alert type="warning" showIcon message="你还没有可用的用户 Key：先到「我的 Key」申请" />
        )}
      </FormField>
      <FormField label="参数（JSON）">
        <Input.TextArea rows={6} value={args} onChange={(e) => setArgs(e.target.value)} style={{ fontFamily: "var(--mono)" }} />
      </FormField>
      {out && "parse" in out && <Alert type="error" showIcon message={out.parse} />}
      {refused && s.can_assign && (
        <Alert
          type="warning"
          showIcon
          message={granted ? "已经授权，还在生效" : "这把 Key 还没有被授权使用这个工具"}
          description={
            granted
              ? "授权最长 30 秒生效，稍等再点「调用」。"
              : "你能给这个服务授权，可以直接授给这把 Key。之后用它在别的地方也能调用这个工具；要收回在「谁能用」里操作。"
          }
          action={
            !granted && (
              <Button
                size="small"
                type="primary"
                disabled={!grantsQ.data}
                loading={grants.set.isPending || actions.call.isPending}
                onClick={grantAndRun}
              >
                授权并重试
              </Button>
            )
          }
        />
      )}
      {out && !("parse" in out) && !(refused && s.can_assign) && (
        <>
          <div className={styles.secTitle}>
            {out.error ? (out.error.data?.forwarded ? "服务返回了错误" : "没有调到服务") : "调用结果"}
          </div>
          <pre className={styles.code}>{json(out.error ?? out.result)}</pre>
          {out.trace_id && (
            <div className={styles.muted} style={{ fontSize: 12 }}>
              trace_id <Typography.Text copyable code>{out.trace_id}</Typography.Text>（在追踪系统里按它查这次调用的 Span）
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

function ConnTab({ service: s }: { service: GwServiceDetail }) {
  const { message } = AntdApp.useApp();
  const actions = useGwServiceActions(s.name);
  const [editing, setEditing] = useState<"conn" | "cred">();
  const ids = s.kind === "grpc" ? "metadata x-auth-uid、x-uid（使用者）" : "请求头 X-Auth-Uid、X-Uid（使用者）";
  const traceparent = { mcp: "请求头 traceparent，并写进 params._meta", rest: "请求头 traceparent", grpc: "metadata traceparent" }[s.kind];

  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
      <div>
        <div className={styles.secTitle}>
          连接
          <span style={{ flex: 1 }} />
          {s.can_manage && (
            <>
              <Button
                size="small"
                loading={actions.test.isPending}
                onClick={() =>
                  actions.test.mutate(undefined, {
                    onSuccess: (r) => (r.ok ? message.success(r.detail) : message.error(r.detail)),
                    onError: (e) => message.error(errorText(e)),
                  })
                }
              >
                测试连接
              </Button>
              <Button size="small" onClick={() => setEditing("conn")}>
                编辑
              </Button>
            </>
          )}
        </div>
        {connectionRows(s.kind, s.connection).map(([k, v]) => (
          <div key={k} className={styles.kv}>
            <span>{k}</span>
            <span style={{ textAlign: "right", wordBreak: "break-all" }}>{v}</span>
          </div>
        ))}
      </div>
      <div>
        <div className={styles.secTitle}>
          认证与身份传递
          <span style={{ flex: 1 }} />
          {s.can_manage && (
            <Button size="small" onClick={() => setEditing("cred")}>
              替换凭据
            </Button>
          )}
        </div>
        <div className={styles.kv}>
          <span>服务凭据</span>
          <span>{credentialLabel(s.credential)}</span>
        </div>
        <div className={styles.kv}>
          <span>调用者身份</span>
          <span>{s.pass_identity ? `${ids}，以及 X-Run-Id、X-Thread-Id` : "不传（上游不区分调用者）"}</span>
        </div>
        <div className={styles.kv}>
          <span>追踪上下文</span>
          <span>{traceparent}</span>
        </div>
        <div className={styles.kv}>
          <span>调用方的 Key</span>
          <span>不会传给服务</span>
        </div>
      </div>
      {editing === "conn" && <ConnectionModal service={s} onClose={() => setEditing(undefined)} />}
      {editing === "cred" && <CredentialModal service={s} onClose={() => setEditing(undefined)} />}
    </div>
  );
}

function ConnectionModal({ service: s, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const actions = useGwServiceActions(s.name);
  const [connection, setConnection] = useState<Connection>(connectionOf(s.kind, s.connection));
  const [passIdentity, setPassIdentity] = useState(s.pass_identity);
  return (
    <Modal
      open
      width={720}
      title={`编辑连接 · ${s.display_name}`}
      okText="保存"
      okButtonProps={{ loading: actions.connection.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.connection.mutate(
          { connection: connectionBody(s.kind, connection), pass_identity: passIdentity },
          {
            onSuccess: () => {
              message.success(s.kind === "mcp" ? "已保存连接，并重新拉取了工具定义" : "已保存连接");
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <ConnectionFields kind={s.kind} value={connection} onChange={setConnection} />
      <IdentityCheckbox kind={s.kind} value={passIdentity} onChange={setPassIdentity} />
    </Modal>
  );
}

function CredentialModal({ service: s, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const actions = useGwServiceActions(s.name);
  const [credential, setCredential] = useState<GwCredentialIn>(credentialOf(s.credential));
  return (
    <Modal
      open
      width={640}
      title={`替换凭据 · ${s.display_name}`}
      okText="保存"
      okButtonProps={{ loading: actions.credential.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.credential.mutate(credentialBody(credential), {
          onSuccess: () => {
            message.success("已替换凭据，下一次调用开始生效");
            onClose();
          },
          onError: (e) => message.error(errorText(e)),
        })
      }
    >
      <CredentialFields kind={s.kind} value={credential} onChange={setCredential} saved={s.credential} />
    </Modal>
  );
}

function EditServiceModal({ service: s, onClose }: { service: GwServiceDetail; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const actions = useGwServiceActions(s.name);
  const [displayName, setDisplayName] = useState(s.display_name);
  const [description, setDescription] = useState(s.description);
  const [visibility, setVisibility] = useState<GwVisibility>(s.visibility);
  return (
    <Modal
      open
      title={`编辑「${s.display_name}」`}
      okText="保存"
      okButtonProps={{ loading: actions.patch.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.patch.mutate(
          { display_name: displayName.trim(), description: description.trim(), visibility },
          {
            onSuccess: () => {
              message.success("已保存");
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <FormField label="服务名" hint="登记后不能修改">
        <Input value={s.name} disabled />
      </FormField>
      <FormField label="显示名称">
        <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={100} />
      </FormField>
      <FormField label="描述">
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
      </FormField>
      <FormField
        label="可见性"
        hint={
          visibility === s.visibility ? undefined : visibility === "public" ? (
            "改成公开后，任何有效的 Key 都能用全部工具；现有授权保留但不起作用，改回私有时恢复。"
          ) : (
            <span style={{ color: "var(--danger)" }}>改成私有后，没有授权的 Key 立即不能再用（各实例的判权缓存最长 30 秒）。</span>
          )
        }
      >
        <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value)}>
          <Radio value="private">私有：按授给 Key 的权限调用</Radio>
          <Radio value="public">公开：任何 Key 都能用全部工具</Radio>
        </Radio.Group>
      </FormField>
    </Modal>
  );
}

function RefsTab({ name }: { name: string }) {
  const refsQ = useMcpServer(name);
  const refs = (refsQ.data?.referenced_by ?? []) as Array<Record<string, unknown>>;
  if (refsQ.isPending) return <Skeleton active paragraph={{ rows: 3 }} />;
  if (refsQ.error) return <Alert type="warning" showIcon message={errorText(refsQ.error, "暂时看不到在用的智能体：")} />;
  if (!refs.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="没有智能体引用它" />;
  return (
    <>
      {refs.map((r) => (
        <div key={`${String(r.agent_id)}-${String(r.subagent ?? "")}`} className={styles.kv}>
          <span>
            <Link href={`/agents/${String(r.agent_id)}`}>{String(r.agent_name)}</Link> v{String(r.agent_version)}
            {r.subagent ? ` → ${String(r.subagent)}` : ""}
          </span>
          <span>{(r.tools as string[]).join(", ")}</span>
        </div>
      ))}
    </>
  );
}
