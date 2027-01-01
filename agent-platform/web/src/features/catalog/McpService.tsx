"use client";

import { DataTable, errorText, Icon, ListToolbar, PageHead, Rich, RowActions } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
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

import { t } from "@/i18n";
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
      title: t("service.disableTitle", { name: d.display_name }),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      width: 520,
      content: (
        <>
          <p>{t("service.disableWarning")}</p>
          <UsedBy name={d.name} />
        </>
      ),
      onOk: () =>
        actions.setEnabled.mutateAsync(false).then(
          () => message.success(t("common.disabled")),
          (e: Error) => message.error(errorText(e)),
        ),
    });
  const enable = () =>
    actions.setEnabled.mutate(true, {
      onSuccess: () => message.success(t("common.enabled")),
      onError: (e) => message.error(errorText(e)),
    });

  const endpoint = me.public_url ? `${me.public_url}/mcp/${d.name}` : null;
  const items = [
    { key: "tools", label: t("service.tools", { count: d.tools.length }), children: <ToolsTab service={d} me={me} /> },
    ...(d.can_assign ? [{ key: "grants", label: t("mcp.whoCanUse"), children: <ServiceGrants service={d} /> }] : []),
    ...(d.can_assign || d.can_manage ? [{ key: "conn", label: t("service.connectionSettings"), children: <ConnTab service={d} /> }] : []),
    { key: "refs", label: t("service.agentsUsing"), children: <RefsTab name={d.name} /> },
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
              <Tag>{d.visibility === "public" ? t("gateway.public") : t("mcp.needsAuthorization")}</Tag>
              {!d.enabled && <Tag>{t("common.disabled")}</Tag>}
            </>
          }
          sub={d.description || <span style={{ fontFamily: "var(--mono)" }}>{d.name}</span>}
          extra={
            d.can_manage && (
              <>
                <RowActions
                  items={[
                    d.enabled
                      ? { key: "disable", label: t("common.disable"), danger: true, onClick: disable }
                      : { key: "enable", label: t("common.enable"), loading: actions.setEnabled.isPending, onClick: enable },
                  ]}
                />
                <Button onClick={() => setEditing(true)}>{t("common.edit")}</Button>
              </>
            )
          }
        />
      }
    >
      {endpoint && (
        <div className={styles.muted} style={{ fontSize: 12.5 }}>
          {t("service.clientAddress")}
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
  if (q.isPending) return <span className={styles.muted}>{t("service.checkingAgents")}</span>;
  if (q.error) return <Alert type="warning" showIcon message={errorText(q.error, t("service.agentsUnknown"))} />;
  const refs = (q.data.referenced_by ?? []) as unknown as { agent_id: string; agent_name: string; tools: string[] }[];
  const names = [
    ...new Map(refs.filter((r) => !tool || r.tools.includes(tool)).map((r) => [r.agent_id, r.agent_name])).values(),
  ];
  if (!names.length) return <span className={styles.muted}>{t("service.noAgents")}</span>;
  return (
    <Alert
      type="warning"
      showIcon
      message={t("service.agentsAffected", { count: names.length, what: tool ? t("service.thisTool") : t("service.thisService") })}
      description={names.slice(0, 10).join(t("common.listSeparator")) + (names.length > 10 ? t("workspace.andMore", { count: names.length }) : "")}
    />
  );
}

const grpcMappingOf = (t: GwTool) => t.mapping as unknown as GwGrpcMapping;

function mappingCell(s: GwServiceDetail, gwTool: GwTool) {
  if (s.kind === "rest") {
    const m = restMappingOf(gwTool.mapping);
    return <code>{`${m.method} ${m.path}`}</code>;
  }
  if (s.kind === "grpc") {
    const m = grpcMappingOf(gwTool);
    return (
      <span>
        <code>{m.method}</code>
        {m.stream !== "unary" && <Tag style={{ marginLeft: 4 }}>{STREAM_LABEL[m.stream]}</Tag>}
      </span>
    );
  }
  return <span className={styles.muted}>{t("service.builtInTools")}</span>;
}

const BRIEF_CHARS = 15;

function DescriptionTooShort({ about }: { about: string }) {
  if (about.trim().length >= BRIEF_CHARS) return null;
  return (
    <Tooltip title={t("service.descriptionTooShortHint")}>
      <Tag color="warning" style={{ marginLeft: 6 }}>{t("service.descriptionTooShort")}</Tag>
    </Tooltip>
  );
}

function ToolStatus({ t: one }: { t: GwTool }) {
  if (one.status === "disabled") return <Tag>{t("common.disabled")}</Tag>;
  if (one.issues.length)
    return (
      <Tooltip title={clauses(one.issues)}>
        <Tag color="error">{t("mcp.invalidDefinition")}</Tag>
      </Tooltip>
    );
  return <Tag color="success">{t("route.ok")}</Tag>;
}

function myKeyCell(s: GwServiceDetail, gwTool: GwTool) {
  switch (s.my.scope) {
    case "public":
      return t("service.scopePublic");
    case "all":
      return t("service.scopeService");
    case "tools":
      return s.my.tools.includes(gwTool.name) ? t("service.scopeTool") : <span className={styles.muted}>{t("service.notAuthorized")}</span>;
    case "no_key":
      return <span className={styles.muted}>{t("service.noKey")}</span>;
    default:
      return <span className={styles.muted}>{t("service.notAuthorized")}</span>;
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

  const disable = (gwTool: GwTool) =>
    modal.confirm({
      title: t("service.disableTool", { name: gwTool.name }),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      width: 520,
      content: (
        <>
          <p>{t("service.disableToolWarning")}</p>
          <UsedBy name={s.name} tool={gwTool.name} />
        </>
      ),
      onOk: () =>
        tools.setEnabled.mutateAsync({ tool: gwTool.name, on: false }).then(
          () => message.success(t("service.toolDisabled", { name: s.name, service: gwTool.name })),
          (e: Error) => message.error(errorText(e)),
        ),
    });

  const head = {
    mcp: t("service.syncedAt", { time: relativeTime(s.fetched_at) }),
    rest: t("service.savedNote", { source: specUrl ? t("service.importedFrom", { url: specUrl }) : t("service.enteredManually") }),
    grpc: t("service.grpcNote", { source: s.connection.discovery === "descriptor" ? t("gateway.descriptorFile") : t("gateway.serverReflection"), services: services.length ? t("service.grpcServices", { services: services.join(t("common.listSeparator")) }) : "" }),
  }[s.kind];

  return (
    <>
      {s.fetch_error && (
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={t("service.lastFetchFailed")} description={s.fetch_error} />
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
                      onSuccess: () => message.success(t("service.toolsSynced")),
                      onError: (e) => message.error(errorText(e)),
                    })
                  }
                >
                  {t("service.refreshNow")}
                </Button>
              )}
              {s.kind === "rest" && specUrl && <Button onClick={() => setRediscovering(true)}>{t("service.reimport")}</Button>}
              {s.kind === "grpc" && <Button onClick={() => setRediscovering(true)}>{t("service.rediscover")}</Button>}
              {s.kind === "rest" && (
                <Button type="primary" icon={<Icon name="plus" size={13} />} onClick={() => setViewing("new")}>
                  {t("service.addApi")}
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
        empty={t("service.noTools")}
        columns={[
          {
            title: t("gateway.tool"),
            render: (_, t) => (
              <div>
                <span className={styles.toolName}>{t.name}</span>
                {manage && <DescriptionTooShort about={t.description} />}
                <div className={styles.desc2}>{t.description}</div>
              </div>
            ),
          },
          { title: t("gateway.effect"), width: 100, render: (_, t) => <EffectTag effect={t.effect} /> },
          { title: t("service.mapsTo"), width: 220, render: (_, t) => mappingCell(s, t) },
          { title: t("common.status"), width: 100, render: (_, t) => <ToolStatus t={t} /> },
          { title: t("nav.myKeys"), width: 100, render: (_, t) => myKeyCell(s, t) },
          {
            title: "",
            width: 170,
            render: (_, one) => (
              <RowActions
                items={[
                  { key: "view", label: manage && s.kind !== "mcp" ? t("common.edit") : t("common.view"), primary: true, onClick: () => setViewing(one) },
                  { key: "try", label: t("service.try"), primary: true, disabled: !one.callable || !s.enabled, onClick: () => setTrying(one) },
                  manage &&
                    (one.status === "active"
                      ? { key: "disable", label: t("common.disable"), danger: true, onClick: () => disable(one) }
                      : {
                          key: "enable",
                          label: t("common.enable"),
                          onClick: () =>
                            tools.setEnabled.mutate(
                              { tool: one.name, on: true },
                              { onSuccess: () => message.success(t("service.toolEnabled", { name: one.name })), onError: (e) => message.error(errorText(e)) },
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
          <Rich>{t.rich("service.removedTools", { tools: <span className={styles.del}>{s.removed_tools.join(t("common.listSeparator"))}</span> })}</Rich>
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
      empty={t("service.noParams")}
      columns={[
        { title: t("common.parameter"), dataIndex: "name", render: (v: string) => <code>{v}</code> },
        { title: t("common.type"), dataIndex: "type", width: 100, render: (v: string) => <code>{v}</code> },
        { title: t("common.required"), dataIndex: "required", width: 60, render: (v: boolean) => (v ? t("service.yes") : "") },
        { title: t("common.notes"), dataIndex: "description" },
      ]}
    />
  );
}

function ToolModal({ service: s, tool, onClose }: { service: GwServiceDetail; tool: GwTool | null; onClose: () => void }) {
  const { modal, message } = AntdApp.useApp();
  const actions = useGwToolActions(s.name);
  const isNew = tool === null;
  const editable = s.can_manage && s.kind !== "mcp";
  const rest = s.kind === "rest";
  const [name, setName] = useState(tool?.name ?? "");
  const [description, setDescription] = useState(tool?.description ?? "");
  const [effect, setEffect] = useState<GwEffect>(tool?.effect ?? "read");
  const [mapping, setMapping] = useState<GwRestMapping>(restMappingOf(tool?.mapping));

  const preview = {
    name: tool?.name ?? (name || t("service.toolNameSlot")),
    description,
    inputSchema: rest && editable ? previewSchema(mapping.params) : (tool?.input_schema ?? {}),
    annotations: annotationsOf(effect),
  };

  if (!editable && tool) {
    const base = String(s.connection.base_url ?? "");
    const saved = restMappingOf(tool.mapping);
    return (
      <Modal open width={820} title={`${s.name} · ${tool.name}`} onCancel={onClose} footer={<Button onClick={onClose}>{t("common.close")}</Button>}>
        <div className={styles.kv}>
          <span>{t("common.description")}</span>
          <span>{tool.description}</span>
        </div>
        <div className={styles.kv}>
          <span>{t("gateway.effect")}</span>
          <span>
            <EffectTag effect={tool.effect} />
            {s.kind === "mcp" && <span className={styles.muted}>{t("service.effectUnknown")}</span>}
          </span>
        </div>
        <div className={styles.kv}>
          <span>{t("common.status")}</span>
          <span>
            <ToolStatus t={tool} />
          </span>
        </div>
        <div className={styles.kv}>
          <span>{t("service.mapsTo")}</span>
          <span>
            {s.kind === "rest" ? (
              <code>{`${saved.method} ${base}${saved.path}`}</code>
            ) : s.kind === "grpc" ? (
              <code>{t("service.methodStream", { method: grpcMappingOf(tool).method, stream: STREAM_LABEL[grpcMappingOf(tool).stream] })}</code>
            ) : (
              <>
                <Rich>{t.rich("service.sameNameTool", { url: <code>{String(s.connection.url ?? "")}</code> })}</Rich>
              </>
            )}
          </span>
        </div>
        {tool.issues.length > 0 && <Alert type="error" showIcon style={{ margin: "12px 0" }} message={clauses(tool.issues)} />}
        <div className={styles.secTitle}>{t("common.parameters")}</div>
        <ParamTable schema={tool.input_schema} />
        <details style={{ marginTop: 12 }}>
          <summary className={styles.muted}>{t("service.modelSees")}</summary>
          <pre className={styles.code}>{json({ ...preview, annotations: tool.annotations ?? preview.annotations })}</pre>
        </details>
      </Modal>
    );
  }

  const save = () => {
    if (!description.trim()) {
      message.error(t("service.descriptionRequired"));
      return;
    }
    const toolName = tool?.name ?? name;
    const done = (verb: string) => () => {
      message.success(`${verb} ${toolName}`);
      onClose();
    };
    const fail = (e: Error) => message.error(errorText(e));
    if (tool === null) {
      actions.add.mutate({ name, description: description.trim(), effect, mapping }, { onSuccess: done(t("service.added")), onError: fail });
    } else {
      actions.update.mutate(
        { tool: tool.name, description: description.trim(), effect, ...(rest ? { mapping } : {}) },
        { onSuccess: done(t("common.saved")), onError: fail },
      );
    }
  };

  const del = () =>
    tool &&
    modal.confirm({
      title: t("service.deleteToolNamed", { name: tool.name }),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      content: t("service.deleteToolWarning"),
      onOk: () =>
        actions.remove.mutateAsync(tool.name).then(
          () => {
            message.success(t("service.toolDeleted", { name: tool.name }));
            onClose();
          },
          (e: Error) => message.error(errorText(e)),
        ),
    });

  return (
    <Modal
      open
      width={980}
      title={tool === null ? t("service.addApiFor", { service: s.display_name }) : t("service.editTool", { name: tool.name })}
      onCancel={onClose}
      footer={
        <div style={{ display: "flex" }}>
          {!isNew && rest && (
            <Button danger onClick={del}>
              {t("service.deleteTool")}
            </Button>
          )}
          <span style={{ flex: 1 }} />
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="primary" loading={actions.add.isPending || actions.update.isPending} onClick={save}>
            {t("common.save")}
          </Button>
        </div>
      }
    >
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField
          label={t("gateway.toolName")}
          hint={isNew ? t("service.fixedAfterSave") : t("service.fixed")}
        >
          <Input value={name} disabled={!isNew} onChange={(e) => setName(e.target.value.trim())} placeholder={t("service.toolNameHint")} />
        </FormField>
        <FormField label={t("gateway.effect")} hint={t("service.effectHint")}>
          <Select
            value={effect}
            onChange={setEffect}
            options={Object.entries(GW_EFFECT).map(([value, e]) => ({ value, label: e.label }))}
          />
        </FormField>
      </div>
      <FormField label={t("common.description")}>
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} placeholder={t("service.descriptionHint")} />
      </FormField>
      {rest ? (
        <RestMappingFields value={mapping} onChange={setMapping} baseUrl={String(s.connection.base_url ?? "")} />
      ) : (
        tool && (
          <>
            <div className={styles.secTitle}>{t("gateway.method")}</div>
            <div className={styles.kv}>
              <span>{t("service.grpcMethod")}</span>
              <code>{grpcMappingOf(tool).method}</code>
            </div>
            <div className={styles.kv}>
              <span>{t("gateway.streaming")}</span>
              <span>
                {STREAM_LABEL[grpcMappingOf(tool).stream]}
                {grpcMappingOf(tool).stream === "server" ? t("service.streamCombined") : ""}
              </span>
            </div>
            <div className={styles.kv}>
              <span>{t("service.requestMessage")}</span>
              <code>{grpcMappingOf(tool).request}</code>
            </div>
            <div style={{ marginTop: 12 }}>
              <ParamTable schema={tool.input_schema} />
            </div>
            <div className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
              {t("service.protoHint")}
            </div>
          </>
        )
      )}
      <details style={{ marginTop: 12 }}>
        <summary className={styles.muted}>{t("service.modelSeesPreview")}</summary>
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
  const title = s.kind === "rest" ? t("service.reimportOpenapi") : t("service.rediscoverMethods");

  return (
    <Modal
      open
      width={880}
      title={`${title} · ${s.display_name}`}
      okText={t("service.importSelected")}
      okButtonProps={{ disabled: !picked.length, loading: actions.importTools.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.importTools.mutate(
          { selected: picked, descriptor },
          {
            onSuccess: (added) => {
              message.success(t("service.imported", { count: added.length }));
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <p className={styles.muted}>
        {t("service.reimportHint", { action: s.kind === "rest" ? t("service.actionReadApi") : t("service.actionListMethods") })}
      </p>
      {needsFile && <DescriptorUpload value={descriptor} onChange={setDescriptor} />}
      <Button size="small" loading={actions.rediscover.isPending} disabled={needsFile && !descriptor} onClick={run}>
        {s.kind === "rest" ? t("mcp.parseOpenapi") : t("mcp.discoverMethods")}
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
  const ex: Record<string, unknown> = { string: t("service.example"), integer: 1, number: 1.5, boolean: true, array: [], object: {} };
  return Object.fromEntries(schemaParams(schema).filter((p) => p.required).map((p) => [p.name, ex[p.type] ?? null]));
}

function TryModal({ service: s, tool, me, onClose }: { service: GwServiceDetail; tool: GwTool; me: GwMe; onClose: () => void }) {
  const actions = useGwToolActions(s.name);
  const grants = useGwGrantActions(s.name);
  const grantsQ = useGwGrants(s.name, s.can_assign);
  const [granted, setGranted] = useState(false);
  const myQ = useGwMyKey();
  const [picked, setPicked] = useState<GwKeyRef>();
  const own = myQ.data?.status === "active" ? myQ.data : undefined;
  const [args, setArgs] = useState(json(sampleArgs(tool.input_schema)));
  const [out, setOut] = useState<GwTryOut | { parse: ReactNode }>();
  const chosen = me.can_manage ? picked?.id : own?.id;
  const refused = !!out && !("parse" in out) && out.error?.data?.reason === "forbidden";

  const grantAndRun = () => {
    if (!chosen || !grantsQ.data) return;
    const had = grantsQ.data.keys.find((x) => x.key.id === chosen)?.tools ?? [];
    grants.set.mutate(
      { key_id: chosen, scope: "tools", tools: [...new Set([...had, tool.name])] },
      {
        onSuccess: () => {
          setGranted(true);
          run();
        },
        onError: (e) => setOut({ parse: errorText(e, t("service.authorizeFailed")) }),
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
    actions.call.mutate({ tool: tool.name, key_id: chosen, arguments: parsed }, { onSuccess: setOut, onError: (e) => setOut({ parse: errorText(e) }) });
  };

  return (
    <Modal
      open
      width={820}
      title={t("service.tryTitle", { name: s.name, service: tool.name })}
      okText={t("service.call")}
      okButtonProps={{ disabled: !chosen, loading: actions.call.isPending }}
      onOk={run}
      onCancel={onClose}
      cancelText={t("common.close")}
    >
      <FormField
        label={t("service.whichKey")}
        hint={
          <>
            {t("service.whichKeyHint")}
            {tool.effect !== "read" && <b> {t("service.hasEffect")}</b>}
          </>
        }
      >
        {me.can_manage ? (
          <KeySelect value={picked} onChange={setPicked} activeOnly />
        ) : own ? (
          <span>
            <Rich>{t.rich("service.myUserKey", { masked: <code>{own.masked}</code> })}</Rich>
          </span>
        ) : (
          <Alert type="warning" showIcon message={t("service.noUserKey")} />
        )}
      </FormField>
      <FormField label={t("service.paramsJson")}>
        <Input.TextArea rows={6} value={args} onChange={(e) => setArgs(e.target.value)} style={{ fontFamily: "var(--mono)" }} />
      </FormField>
      {out && "parse" in out && <Alert type="error" showIcon message={out.parse} />}
      {refused && s.can_assign && (
        <Alert
          type="warning"
          showIcon
          message={granted ? t("service.grantPending") : t("service.keyNotAuthorized")}
          description={
            granted
              ? t("service.grantPendingHint")
              : t("service.canAuthorize")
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
                {t("service.authorizeAndRetry")}
              </Button>
            )
          }
        />
      )}
      {out && !("parse" in out) && !(refused && s.can_assign) && (
        <>
          <div className={styles.secTitle}>
            {out.error ? (out.error.data?.forwarded ? t("service.returnedError") : t("service.notReached")) : t("service.callResult")}
          </div>
          <pre className={styles.code}>{json(out.error ?? out.result)}</pre>
          {out.trace_id && (
            <div className={styles.muted} style={{ fontSize: 12 }}>
              <Rich>{t.rich("service.traceHint", { traceId: <Typography.Text copyable code>{out.trace_id}</Typography.Text> })}</Rich>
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
  const ids = s.kind === "grpc" ? t("service.identityMetadata") : t("service.identityHeaders");
  const traceparent = { mcp: t("service.traceHeaderAndMeta"), rest: t("service.traceHeader"), grpc: "metadata traceparent" }[s.kind];

  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
      <div>
        <div className={styles.secTitle}>
          {t("mcp.connection")}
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
                {t("common.testConnection")}
              </Button>
              <Button size="small" onClick={() => setEditing("conn")}>
                {t("common.edit")}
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
          {t("service.authAndIdentity")}
          <span style={{ flex: 1 }} />
          {s.can_manage && (
            <Button size="small" onClick={() => setEditing("cred")}>
              {t("service.replaceCredential")}
            </Button>
          )}
        </div>
        <div className={styles.kv}>
          <span>{t("service.credential")}</span>
          <span>{credentialLabel(s.credential)}</span>
        </div>
        <div className={styles.kv}>
          <span>{t("service.callerIdentity")}</span>
          <span>{s.pass_identity ? t("service.identityWithRun", { ids }) : t("service.identityNotSent")}</span>
        </div>
        <div className={styles.kv}>
          <span>{t("service.traceContext")}</span>
          <span>{traceparent}</span>
        </div>
        <div className={styles.kv}>
          <span>{t("service.callerKey")}</span>
          <span>{t("service.callerKeyNote")}</span>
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
      title={t("service.editConnectionOf", { name: s.display_name })}
      okText={t("common.save")}
      okButtonProps={{ loading: actions.connection.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.connection.mutate(
          { connection: connectionBody(s.kind, connection), pass_identity: passIdentity },
          {
            onSuccess: () => {
              message.success(s.kind === "mcp" ? t("service.connectionSavedAndFetched") : t("service.connectionSaved"));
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
      title={t("service.replaceCredentialOf", { name: s.display_name })}
      okText={t("common.save")}
      okButtonProps={{ loading: actions.credential.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.credential.mutate(credentialBody(credential), {
          onSuccess: () => {
            message.success(t("service.credentialReplaced"));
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
      title={t("service.editTitle", { name: s.display_name })}
      okText={t("common.save")}
      okButtonProps={{ loading: actions.patch.isPending }}
      onCancel={onClose}
      onOk={() =>
        actions.patch.mutate(
          { display_name: displayName.trim(), description: description.trim(), visibility },
          {
            onSuccess: () => {
              message.success(t("common.saved"));
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <FormField label={t("service.serviceName")} hint={t("service.fixedAfterRegister")}>
        <Input value={s.name} disabled />
      </FormField>
      <FormField label={t("common.displayName")}>
        <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={100} />
      </FormField>
      <FormField label={t("common.description")}>
        <Input.TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
      </FormField>
      <FormField
        label={t("service.visibility")}
        hint={
          visibility === s.visibility ? undefined : visibility === "public" ? (
            t("service.toPublicNote")
          ) : (
            <span style={{ color: "var(--danger)" }}>{t("service.toPrivateNote")}</span>
          )
        }
      >
        <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value)}>
          <Radio value="private">{t("service.privateOption")}</Radio>
          <Radio value="public">{t("service.publicOption")}</Radio>
        </Radio.Group>
      </FormField>
    </Modal>
  );
}

function RefsTab({ name }: { name: string }) {
  const refsQ = useMcpServer(name);
  const refs = (refsQ.data?.referenced_by ?? []) as Array<Record<string, unknown>>;
  if (refsQ.isPending) return <Skeleton active paragraph={{ rows: 3 }} />;
  if (refsQ.error) return <Alert type="warning" showIcon message={errorText(refsQ.error, t("service.agentsLoadFailed"))} />;
  if (!refs.length) return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("service.noAgentReferences")} />;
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
