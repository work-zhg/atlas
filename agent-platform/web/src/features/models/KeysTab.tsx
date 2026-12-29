"use client";

import {
  Alert,
  App as AntdApp,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Progress,
  Segmented,
  Select,
  Space,
  Tag,
  Typography,
} from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import {
  MG_CLIENT_TYPE,
  MG_KEY_MODEL_STATE,
  MG_KEY_STATUS,
  type MgKey,
  type MgKeyCaps,
  type MgKeyIn,
  type MgKeyStatus,
  type MgKeyWithSecret,
  type MgModel,
  useMgClientTypes,
  useMgKeyAdminActions,
  useMgKeys,
  useMgModels,
  useMgMyKeyActions,
  useMgMyKeys,
} from "@/api/model-gateway";
import { PageFrame } from "@/components/PageFrame";
import styles from "@/features/catalog/catalog.module.css";
import { toMinute } from "@/lib/time";
import {
  CountFilter,
  DataTable,
  date,
  EmptyState,
  errorText,
  Icon,
  ListToolbar,
  PAGE_SIZE,
  PageHead,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { MgGate } from "./ModelsPage";
import { FORMAT_HINT, keyExpired, money, snippet, type SnippetKind } from "./shared";

function KeysPage({ title, sub, action, toolbar, children }: {
  title: string;
  sub?: string;
  action?: React.ReactNode;
  toolbar?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <PageFrame
      head={
        <>
          <PageHead title={title} sub={sub} extra={action} />
          {toolbar}
        </>
      }
    >
      {children}
    </PageFrame>
  );
}

export function MgUserKeyPage() {
  return <MgGate>{(me) => <MyKeys gatewayUrl={me.gateway_url} />}</MgGate>;
}

export function MgKeyAdminPage() {
  return (
    <MgGate>
      {(me) =>
        me.can_manage ? (
          <AllKeys />
        ) : (
          <KeysPage title={t("nav.keyManagement")}>
            <EmptyState>{t("key.adminOnlyAll")}</EmptyState>
          </KeysPage>
        )
      }
    </MgGate>
  );
}

const selectable = (models: MgModel[]) => models.filter((m) => m.enabled);

function KeyModels({ k }: { k: MgKey }) {
  if (!k.models.length) return <span style={{ color: "var(--warning)" }}>{t("key.nothingAssigned")}</span>;
  return (
    <span>
      {k.models.map((m) => (
        <Tag
          key={m.name}
          title={MG_KEY_MODEL_STATE[m.state] ? t("key.modelState", { state: MG_KEY_MODEL_STATE[m.state] }) : m.name}
          style={{ textDecoration: m.state === "ok" ? undefined : "line-through", color: m.state === "ok" ? undefined : "var(--fg-4)" }}
        >
          {m.display_name || m.name}
        </Tag>
      ))}
    </span>
  );
}

function KeyStatus({ k }: { k: MgKey }) {
  if (k.status === "active" && keyExpired(k)) return <Tag color="error">{t("logins.expired")}</Tag>;
  return (
    <span>
      <Tag color={MG_KEY_STATUS[k.status].color}>{MG_KEY_STATUS[k.status].label}</Tag>
      {k.status === "blocked" && k.block_reason && <div className={styles.desc2}>{k.block_reason}</div>}
    </span>
  );
}

function Usage({ k }: { k: MgKey }) {
  const spent = Number(k.spent_this_month);
  if (k.monthly_budget == null)
    return (
      <div>
        {money(spent)}
        <div className={styles.desc2}>{t("key.noBudgetLimit")}</div>
      </div>
    );
  const budget = Number(k.monthly_budget);
  const pct = budget > 0 ? Math.min(100, Math.round((spent * 100) / budget)) : 100;
  return (
    <div>
      {money(spent)} <span className={styles.muted}>/ {money(budget)}</span>
      <Progress percent={pct} size="small" showInfo={false} status={pct >= 100 ? "exception" : pct >= 80 ? "active" : "normal"} />
    </div>
  );
}

function capsText(caps: MgKeyCaps | null): string {
  if (!caps) return "";
  return [
    caps.monthly_budget == null ? "" : t("key.monthly", { amount: money(Number(caps.monthly_budget)) }),
    caps.rpm ? t("key.rpm", { rpm: caps.rpm }) : "",
    caps.expires_at ? t("key.until", { date: date(caps.expires_at) }) : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

function Limits({ k }: { k: MgKey }) {
  const parts = [k.rpm ? t("key.rpm", { rpm: k.rpm }) : "", k.expires_at ? t("key.expiresOn", { date: date(k.expires_at) }) : ""].filter(Boolean);
  const caps = capsText(k.caps);
  return (
    <div>
      {parts.length ? <span>{parts.join(" · ")}</span> : <span className={styles.muted}>{t("common.unlimited")}</span>}
      {caps && <div className={styles.desc2} style={{ whiteSpace: "normal" }}>{t("key.adminCaps", { caps })}</div>}
    </div>
  );
}

function MyKeys({ gatewayUrl }: { gatewayUrl: string | null }) {
  const { modal, message } = AntdApp.useApp();
  const keysQ = useMgMyKeys();
  const modelsQ = useMgModels();
  const { create, update, reset: resetKey, setBlocked, remove } = useMgMyKeyActions();
  const [editing, setEditing] = useState<{ key?: MgKey }>();
  const [secret, setSecret] = useState<{ title: string; key: MgKeyWithSecret }>();
  const keys = keysQ.data ?? [];
  const allowed = selectable(modelsQ.data ?? []);

  const reset = (k: MgKey) =>
    modal.confirm({
      title: t("key.confirmReset", { label: k.label || k.masked || "" }),
      okText: t("common.reset"),
      content: t("key.resetWarning", { masked: k.masked ?? "" }),
      onOk: () =>
        resetKey.mutateAsync(k.id).then(
          (r) => setSecret({ title: t("key.reset"), key: r }),
          (e: Error) => message.error(errorText(e)),
        ),
    });
  const block = (k: MgKey) =>
    modal.confirm({
      title: t("key.disable"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      content: t("key.disableCallsWarning"),
      onOk: () =>
        setBlocked.mutateAsync({ id: k.id, blocked: true }).then(() => message.success(t("common.disabled")), (e: Error) => message.error(errorText(e))),
    });
  const del = (k: MgKey) =>
    modal.confirm({
      title: t("key.delete"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      content: t("key.deleteWarning", { label: k.label || k.masked || t("key.thisKey") }),
      onOk: () => remove.mutateAsync(k.id).then(() => message.success(t("common.deleted")), (e: Error) => message.error(errorText(e))),
    });

  return (
    <KeysPage
      title={t("nav.myKeys")}
      sub={t("key.myKeysIntro")}
      action={
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing({})}>
          {t("key.new")}
        </Button>
      }
    >
      <DataTable<MgKey>
        rowKey="id"
        loading={keysQ.isPending}
        error={keysQ.error}
        onRetry={() => void keysQ.refetch()}
        dataSource={keys}
        empty={t("key.myKeysEmpty")}
        columns={[
          {
            title: "Key",
            minWidth: 150,
            render: (_, k) => (
              <div>
                <b>{k.label || t("key.unnamed")}</b>
                <div className={styles.desc2} style={{ fontFamily: "var(--mono)" }}>
                  {k.masked}
                </div>
              </div>
            ),
          },
          { title: t("common.model"), render: (_, k) => <KeyModels k={k} /> },
          { title: t("key.spentThisMonth"), width: 160, render: (_, k) => <Usage k={k} /> },
          { title: t("key.limits"), width: 160, render: (_, k) => <Limits k={k} /> },
          { title: t("common.status"), width: 120, render: (_, k) => <KeyStatus k={k} /> },
          { title: t("agent.sortRecentlyUsed"), width: 140, render: (_, k) => toMinute(k.last_used_at) },
          {
            title: t("common.actions"),
            width: 150,
            render: (_, k) => (
              <RowActions
                items={[
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEditing({ key: k }) },
                  { key: "reset", label: t("common.reset"), primary: true, onClick: () => reset(k) },
                  k.status === "blocked"
                    ? {
                        key: "unblock",
                        label: t("common.enable"),
                        onClick: () =>
                          setBlocked.mutate(
                            { id: k.id, blocked: false },
                            { onSuccess: () => message.success(t("common.enabled")), onError: (e) => message.error(errorText(e)) },
                          ),
                      }
                    : { key: "block", label: t("common.disable"), danger: true, onClick: () => block(k) },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => del(k) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && (
        <KeyFormModal
          title={editing.key ? t("key.editTitle", { label: editing.key.label || editing.key.masked }) : t("key.new")}
          okText={editing.key ? t("common.save") : t("common.new")}
          current={editing.key}
          allowed={allowed}
          withLabel
          withModels
          empty={t("key.noUsableModels")}
          loading={create.isPending || update.isPending}
          onClose={() => setEditing(undefined)}
          onSubmit={(body) =>
            editing.key
              ? update.mutate(
                  { id: editing.key.id, body },
                  {
                    onSuccess: () => {
                      message.success(t("key.savedUnchanged"));
                      setEditing(undefined);
                    },
                    onError: (e) => message.error(errorText(e)),
                  },
                )
              : create.mutate(body as MgKeyIn, {
                  onSuccess: (r) => {
                    setEditing(undefined);
                    setSecret({ title: t("key.created"), key: r });
                  },
                  onError: (e) => message.error(errorText(e)),
                })
          }
        />
      )}
      {secret && <SecretModal title={secret.title} k={secret.key} gatewayUrl={gatewayUrl} onClose={() => setSecret(undefined)} />}
    </KeysPage>
  );
}

function SecretModal({ title, k, gatewayUrl, onClose }: { title: string; k: MgKeyWithSecret; gatewayUrl: string | null; onClose: () => void }) {
  const [kind, setKind] = useState<SnippetKind>("claude-code");
  const model = k.models.find((m) => m.state === "ok")?.name ?? k.models[0]?.name ?? t("key.modelNameSlot");
  if (!k.secret) return null;
  return (
    <Modal
      open
      width={640}
      title={title}
      onCancel={onClose}
      footer={
        <Button type="primary" onClick={onClose}>
          {t("key.savedIt")}
        </Button>
      }
    >
      <Typography.Paragraph copyable={{ text: k.secret }} className={styles.code} style={{ marginBottom: 0 }}>
        {k.secret}
      </Typography.Paragraph>
      <Alert type="warning" showIcon style={{ marginTop: 12 }} message={t("key.shownOnce")} />
      <div className={styles.secTitle}>{t("key.howToUse")}</div>
      <Segmented
        value={kind}
        onChange={(v) => setKind(v as typeof kind)}
        style={{ marginBottom: 8 }}
        options={[
          { value: "claude-code", label: "Claude Code" },
          { value: "universal", label: t("key.universalApi") },
          { value: "anthropic", label: t("format.anthropic") },
          { value: "openai", label: t("key.openaiFormat") },
        ]}
      />
      <pre className={styles.code}>{snippet(kind, gatewayUrl, model, k.secret)}</pre>
      <p className={styles.muted} style={{ marginTop: 8 }}>{FORMAT_HINT}</p>
    </Modal>
  );
}

function AllKeys() {
  const { modal, message } = AntdApp.useApp();
  const [type, setType] = useState<"user" | "client">("client");
  const [clientType, setClientType] = useState<string>();
  const [status, setStatus] = useState<MgKeyStatus>();
  const [keyword, setKeyword] = useState("");
  const query = {
    key_type: type,
    client_type: type === "client" ? clientType : undefined,
    status,
    q: useDebounced(keyword.trim(), 300),
  };
  const { page, pagination } = usePaging(JSON.stringify(query));
  const keysQ = useMgKeys({ ...query, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });
  const typesQ = useMgClientTypes();
  const modelsQ = useMgModels();
  const { createClient, update, reset, block, unblock, remove } = useMgKeyAdminActions();
  const [editing, setEditing] = useState<MgKey>();
  const [creating, setCreating] = useState(false);
  const [blocking, setBlocking] = useState<MgKey>();
  const allowed = selectable(modelsQ.data ?? []);
  const typeName = (t: string | null) => (t ? (MG_CLIENT_TYPE[t] ?? t) : "—");
  const title = (k: MgKey) =>
    k.key_type === "client" ? t("key.clientOption", { name: k.name || k.client_code, type: typeName(k.client_type), code: k.client_code }) : `${k.name} · ${k.label || k.masked}`;

  const confirmReset = (k: MgKey) =>
    modal.confirm({
      title: t("key.resetClientKey"),
      okText: t("common.reset"),
      content: t("key.resetClientWarning", { name: title(k) }),
      onOk: () => reset.mutateAsync(k.id).then(() => message.success(t("key.reset")), (e: Error) => message.error(errorText(e))),
    });
  const del = (k: MgKey) =>
    modal.confirm({
      title: t("key.delete"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      content: t("key.deleteClientWarning", { name: title(k), effect: k.client_type === "Agent" ? t("key.agentStops") : k.key_type === "user" ? t("key.holderRecreates") : t("key.featureStops") }),
      onOk: () => remove.mutateAsync(k.id).then(() => message.success(t("common.deleted")), (e: Error) => message.error(errorText(e))),
    });

  return (
    <KeysPage
      title={t("nav.keyManagement")}
      action={
        type === "client" ? (
          <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
            {t("key.newClientKey")}
          </Button>
        ) : undefined
      }
      toolbar={
        <ListToolbar>
          <SearchInput
            placeholder={type === "client" ? t("key.searchClient") : t("key.searchHolder")}
            value={keyword}
            onChange={setKeyword}
          />
          <CountFilter
            value={type}
            onChange={setType}
            options={[
              { value: "client", label: t("key.clientKeys") },
              { value: "user", label: t("key.personalKeys") },
            ]}
          />
          {type === "client" && (
            <Select
              allowClear
              placeholder={t("key.allClientTypes")}
              style={{ width: 170 }}
              value={clientType}
              onChange={setClientType}
              options={(typesQ.data ?? []).map((one) => ({ value: one.code, label: t("key.codePair", { name: typeName(one.code), code: one.code }) }))}
            />
          )}
          <Select
            allowClear
            placeholder={t("common.allStatuses")}
            style={{ width: 130 }}
            value={status}
            onChange={setStatus}
            options={(["active", "pending", "blocked"] as const).map((value) => ({ value, label: MG_KEY_STATUS[value].label }))}
          />
        </ListToolbar>
      }
    >
      <DataTable<MgKey>
        rowKey="id"
        loading={keysQ.isPending}
        error={keysQ.error}
        onRetry={() => void keysQ.refetch()}
        dataSource={keysQ.data?.data ?? []}
        pagination={pagination(keysQ.data?.total)}
        empty={t("key.noMatch")}
        columns={[
          {
            title: type === "client" ? t("key.client") : t("key.holderAndPurpose"),
            minWidth: 150,
            render: (_, k) =>
              k.key_type === "client" ? (
                <div>
                  <b>{k.name || k.client_code}</b>
                  <div className={styles.desc2}>
                    {typeName(k.client_type)} · <code>{k.client_code}</code>
                  </div>
                </div>
              ) : (
                <div>
                  <b>{k.name}</b>
                  <div className={styles.desc2}>{k.label || t("key.unnamed")}</div>
                </div>
              ),
          },
          { title: "Key", width: 120, render: (_, k) => (k.masked ? <code>{k.masked}</code> : <span className={styles.muted}>—</span>) },
          { title: t("common.model"), render: (_, k) => <KeyModels k={k} /> },
          { title: t("key.spentThisMonth"), width: 150, render: (_, k) => <Usage k={k} /> },
          { title: t("key.limits"), width: 140, render: (_, k) => <Limits k={k} /> },
          { title: t("common.status"), width: 130, render: (_, k) => <KeyStatus k={k} /> },
          {
            title: t("common.actions"),
            width: 160,
            render: (_, k) => (
              <RowActions
                items={[
                  {
                    key: "edit",
                    label: k.key_type === "client" ? (k.status === "pending" ? t("key.assignModels") : t("common.edit")) : t("key.setCaps"),
                    primary: true,
                    onClick: () => setEditing(k),
                  },
                  k.key_type === "client" &&
                    k.status !== "pending" && { key: "reset", label: t("common.reset"), primary: true, onClick: () => confirmReset(k) },
                  k.status === "blocked" && {
                    key: "unblock",
                    label: t("common.enable"),
                    onClick: () =>
                      unblock.mutate(k.id, { onSuccess: () => message.success(t("common.enabled")), onError: (e) => message.error(errorText(e)) }),
                  },
                  k.status === "active" && { key: "block", label: t("common.disable"), danger: true, onClick: () => setBlocking(k) },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => del(k) },
                ]}
              />
            ),
          },
        ]}
      />
      {editing && (
        <KeyFormModal
          title={`${editing.key_type === "client" ? t("common.edit") : t("key.setCaps")} · ${title(editing)}`}
          okText={t("common.save")}
          current={editing}
          allowed={allowed}
          withModels={editing.key_type === "client"}
          asCaps={editing.key_type === "user"}
          intro={
            editing.key_type === "user"
              ? t("key.capsHint")
              : undefined
          }
          empty={t("key.noModelsYet")}
          loading={update.isPending}
          onClose={() => setEditing(undefined)}
          onSubmit={(body) =>
            update.mutate(
              { id: editing.id, body },
              {
                onSuccess: () => {
                  message.success(t("common.saved"));
                  setEditing(undefined);
                },
                onError: (e) => message.error(errorText(e)),
              },
            )
          }
        />
      )}
      {blocking && (
        <BlockModal
          k={blocking}
          title={title(blocking)}
          loading={block.isPending}
          onClose={() => setBlocking(undefined)}
          onSubmit={(reason) =>
            block.mutate(
              { id: blocking.id, reason },
              {
                onSuccess: () => {
                  message.success(t("common.disabled"));
                  setBlocking(undefined);
                },
                onError: (e) => message.error(errorText(e)),
              },
            )
          }
        />
      )}
      {creating && (
        <NewClientModal
          types={(typesQ.data ?? []).map((t) => t.code)}
          typeName={typeName}
          loading={createClient.isPending}
          onClose={() => setCreating(false)}
          onSubmit={(body) =>
            createClient.mutate(
              { ...body, label: "", models: [], monthly_budget: null, rpm: null, expires_at: null },
              {
                onSuccess: (k) => {
                  message.success(t("key.clientCreated", { type: k.client_type, code: k.client_code }));
                  setCreating(false);
                  setType("client");
                  setEditing(k);
                },
                onError: (e) => message.error(errorText(e)),
              },
            )
          }
        />
      )}
    </KeysPage>
  );
}

function BlockModal({
  k,
  title,
  loading,
  onClose,
  onSubmit,
}: {
  k: MgKey;
  title: string;
  loading: boolean;
  onClose: () => void;
  onSubmit: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <Modal open title={t("key.disableTitle", { title })} okText={t("common.disable")} okButtonProps={{ danger: true, loading }} onCancel={onClose} onOk={() => onSubmit(reason.trim())}>
      <p>
        {t("key.disableClientWarning", { note: k.client_type === "Agent" ? t("key.agentCantRun") : "" })}
      </p>
      <Input.TextArea
        rows={2}
        maxLength={200}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder={k.key_type === "user" ? t("key.disableReason") : t("common.reason")}
      />
    </Modal>
  );
}

function NewClientModal({
  types,
  typeName,
  loading,
  onClose,
  onSubmit,
}: {
  types: string[];
  typeName: (t: string) => string;
  loading: boolean;
  onClose: () => void;
  onSubmit: (body: { client_type: string; client_code: string; name: string }) => void;
}) {
  const [form] = Form.useForm<{ client_type: string; client_code: string; name: string }>();
  return (
    <Modal
      open
      title={t("key.newClientKey")}
      okText={t("common.new")}
      okButtonProps={{ loading }}
      onCancel={onClose}
      onOk={() =>
        form.validateFields().then((v) => onSubmit({ client_type: v.client_type, client_code: v.client_code.trim(), name: (v.name ?? "").trim() }))
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message={t("key.newClientHint")}
      />
      <Form form={form} layout="vertical" initialValues={{ client_type: types.includes("Service") ? "Service" : types[0] }}>
        <Form.Item name="client_type" label={t("key.clientType")} rules={[{ required: true }]}>
          <Select options={types.map((type) => ({ value: type, label: t("key.clientTypeOption", { name: typeName(type), type }) }))} />
        </Form.Item>
        <Form.Item name="client_code" label={t("key.clientCode")} rules={[{ required: true, whitespace: true, message: t("key.clientCodeRequired") }]}>
          <Input placeholder={t("key.clientCodeExample")} maxLength={128} />
        </Form.Item>
        <Form.Item name="name" label={t("common.name")}>
          <Input placeholder={t("key.clientNameExample")} maxLength={200} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

const DAY = 86_400_000;
const EXPIRY = [
  { value: "never", label: t("key.forever") },
  { value: "30", label: t("key.days30") },
  { value: "90", label: t("key.days90") },
  { value: "180", label: t("key.halfYear") },
  { value: "365", label: t("key.oneYear") },
];

interface KeyValues {
  label?: string;
  models: string[];
  monthly_budget?: number | null;
  rpm?: number | null;
  expiry: string;
}

function KeyFormModal({
  title,
  okText,
  current,
  allowed,
  withLabel,
  withModels,
  asCaps,
  intro,
  empty,
  loading,
  onClose,
  onSubmit,
}: {
  title: string;
  okText: string;
  current?: MgKey;
  allowed: MgModel[];
  withLabel?: boolean;
  withModels?: boolean;
  asCaps?: boolean;
  intro?: string;
  empty: string;
  loading: boolean;
  onClose: () => void;
  onSubmit: (body: Partial<MgKeyIn>) => void;
}) {
  const [form] = Form.useForm<KeyValues>();
  const names = allowed.map((m) => m.name);
  const assigned = current?.models ?? [];
  const stale = assigned.filter((m) => !names.includes(m.name));
  const now = asCaps ? current?.caps : current;
  const caps = asCaps ? null : (current?.caps ?? null);
  const budgetCap = caps?.monthly_budget == null ? undefined : Number(caps.monthly_budget);
  const capDay = caps?.expires_at ? date(caps.expires_at) : "";
  const keepExpiry = now?.expires_at ? "keep" : "never";
  const expiryOptions = [
    ...(now?.expires_at ? [{ value: "keep", label: t("key.expiryUnchanged", { date: date(now.expires_at) }) }] : []),
    ...EXPIRY.filter((o) => !caps?.expires_at || o.value === "never" || Date.now() + Number(o.value) * DAY <= Date.parse(caps.expires_at)).map((o) =>
      o.value === "never" && capDay ? { ...o, label: t("key.expiryByAdmin", { date: capDay }) } : o,
    ),
  ];

  const submit = async () => {
    const v = await form.validateFields();
    const expires_at = v.expiry === "never" ? null : v.expiry === "keep" ? now?.expires_at ?? null : new Date(Date.now() + Number(v.expiry) * DAY).toISOString();
    const body: Partial<MgKeyIn> = { monthly_budget: v.monthly_budget ?? null, rpm: v.rpm ?? null, expires_at };
    if (withLabel) body.label = v.label?.trim() ?? "";
    if (withModels) body.models = v.models;
    onSubmit(body);
  };

  return (
    <Modal open width={600} title={title} okText={okText} okButtonProps={{ loading, disabled: withModels && !allowed.length }} onCancel={onClose} onOk={submit}>
      {intro && <Alert type="info" showIcon style={{ marginBottom: 12 }} message={intro} />}
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          label: current?.label ?? "",
          models: assigned.map((m) => m.name).filter((n) => names.includes(n)),
          monthly_budget: now?.monthly_budget == null ? null : Number(now.monthly_budget),
          rpm: now?.rpm ?? null,
          expiry: keepExpiry,
        }}
      >
        {withLabel && (
          <Form.Item name="label" label={t("key.purpose")} extra={t("key.purposeHint")}>
            <Input maxLength={100} placeholder={t("key.purposeExample")} />
          </Form.Item>
        )}
        {withModels &&
          (allowed.length ? (
            <Form.Item
              name="models"
              label={t("common.model")}
              rules={[{ validator: (_, v: string[]) => (v?.length ? Promise.resolve() : Promise.reject(new Error(t("key.chooseModel")))) }]}
              extra={t("key.newModelsNote")}
            >
              <Checkbox.Group style={{ display: "grid", gap: 6, maxHeight: 260, overflowY: "auto" }}>
                {allowed.map((m) => (
                  <Checkbox key={m.name} value={m.name}>
                    {m.display_name} <span className={styles.muted} style={{ fontFamily: "var(--mono)" }}>{m.name}</span>{" "}
                    {m.visibility === "public" ? <Tag color="blue">{t("key.public")}</Tag> : <Tag>{t("key.private")}</Tag>}
                  </Checkbox>
                ))}
              </Checkbox.Group>
            </Form.Item>
          ) : (
            <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={empty} />
          ))}
        {withModels &&
          stale.map((m) => (
            <div key={m.name} className={styles.muted} style={{ marginBottom: 6 }}>
              <code>{m.name}</code> <span style={{ color: "var(--warning)" }}>{t("key.removedOnSave", { state: MG_KEY_MODEL_STATE[m.state] || t("key.notInRange") })}</span>
            </div>
          ))}
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item
            name="monthly_budget"
            label={asCaps ? t("key.budgetCap") : t("key.budget")}
            style={{ flex: 1 }}
            extra={budgetCap == null ? t("key.budgetHint") : t("key.budgetCapHint", { limit: money(budgetCap) })}
          >
            <InputNumber min={0} max={budgetCap} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item
            name="rpm"
            label={asCaps ? t("key.rpmCap") : t("key.rpmMax")}
            style={{ flex: 1 }}
            extra={caps?.rpm ? t("key.rpmCapHint", { rpm: caps.rpm }) : t("key.blankUnlimited")}
          >
            <InputNumber min={1} max={caps?.rpm ?? undefined} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="expiry" label={asCaps ? t("key.latestExpiry") : t("key.expiry")} style={{ flex: 1 }}>
            <Select options={expiryOptions} />
          </Form.Item>
        </Space.Compact>
      </Form>
    </Modal>
  );
}
