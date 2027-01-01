"use client";

import { Alert, App as AntdApp, Button, Modal, Select, Tag, Typography } from "antd";
import { type ReactNode, useState } from "react";

import { t } from "@/i18n";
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
import { PageFrame } from "@/components/PageFrame";
import { toMinute } from "@/lib/time";
import {
  DataTable,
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
import styles from "./catalog.module.css";
import { AssignModal, KeyScopes } from "./McpGrants";
import { GwGate } from "./McpPage";
import { FormField } from "./McpForms";

function KeysPage({ title, sub, action, children }: { title: string; sub?: string; action?: ReactNode; children: ReactNode }) {
  return <PageFrame head={<PageHead title={title} sub={sub} extra={action} />}>{children}</PageFrame>;
}

export function McpUserKeysPage() {
  return (
    <GwGate>
      {(me) => <UserKeys me={me} />}
    </GwGate>
  );
}

export function McpAgentKeysPage() {
  return (
    <GwGate>
      {(me) =>
        me.can_manage ? (
          <AgentKeys />
        ) : (
          <KeysPage title={t("nav.agentKeys")}>
            <EmptyState>{t("key.adminOnly")}</EmptyState>
          </KeysPage>
        )
      }
    </GwGate>
  );
}

function KeyStatusTag({ k }: { k: GwKey }) {
  if (k.status === "active" && !k.holder_uid) return <Tag color="warning">{t("key.holderMissing")}</Tag>;
  if (k.status === "active" && k.holder_active === false) return <Tag color="error">{t("key.holderInactive")}</Tag>;
  const s = GW_KEY_STATUS[k.status];
  return <Tag color={s.color}>{s.label}</Tag>;
}

function KeyMasked({ k }: { k: GwKey }) {
  return (
    <code>{k.masked}</code>
  );
}

function clientConfig(me: GwMe, names: string[], secret = "${MCP_API_KEY}"): string {
  const base = me.public_url ?? t("key.addressUnknown");
  const servers = Object.fromEntries(
    (names.length ? names : [t("key.serviceNameSlot")]).map((n) => [
      n,
      { type: "http", url: `${base}/mcp/${n}`, headers: { Authorization: `Bearer ${secret}` } },
    ]),
  );
  return JSON.stringify({ mcpServers: servers }, null, 2);
}

function usable(services: GwService[]): GwService[] {
  return services.filter((s) => s.enabled && ["public", "all", "tools"].includes(s.my.scope));
}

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
  const canAssign = me.can_manage || me.owns_all || me.owned_services.length > 0;
  const rows = me.can_manage ? (allQ.data?.data ?? []) : own ? [own] : [];
  const services = usable(servicesQ.data ?? []);

  const show = (title: string) => (k: GwKeySecret) => setSecret({ title, value: k.secret });
  const fail = (e: Error) => message.error(errorText(e));
  const apply = () =>
    modal.confirm({
      title: t("key.requestUserKey"),
      okText: t("key.request"),
      content: t("key.requestHint"),
      onOk: () => mine.apply.mutateAsync().then(show(t("key.requested")), fail),
    });
  const reset = (k: GwKey) =>
    modal.confirm({
      title: t("key.resetUserKey"),
      okText: t("common.reset"),
      content: t("key.resetUserWarning", { masked: k.masked }),
      onOk: () => mine.reset.mutateAsync().then(show(t("key.userKeyReset")), fail),
    });
  const block = (k: GwKey) =>
    modal.confirm({
      title: t("key.disable"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      content: t("key.disableWarning"),
      onOk: () =>
        (k.id === own?.id ? mine.setBlocked.mutateAsync(true) : others.act.mutateAsync({ id: k.id, action: "block" })).then(
          () => message.success(t("common.disabled")),
          fail,
        ),
    });
  const unblock = (k: GwKey) =>
    (k.id === own?.id ? mine.setBlocked.mutateAsync(false) : others.act.mutateAsync({ id: k.id, action: "unblock" })).then(
      () => message.success(t("common.enabled")),
      fail,
    );
  const del = (k: GwKey) =>
    modal.confirm({
      title: t("key.deleteUserKey"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      content: t("key.deleteUserWarning", { masked: k.masked }),
      onOk: () => mine.remove.mutateAsync().then(() => message.success(t("common.deleted")), fail),
    });

  return (
    <KeysPage
      title={t("nav.myKeys")}
      sub={t("key.userKeyIntro")}
      action={
        !own &&
        myQ.isSuccess && (
          <Button type="primary" icon={<Icon name="plus" size={14} />} loading={mine.apply.isPending} onClick={apply}>
            {t("key.requestUserKey")}
          </Button>
        )
      }
    >
      <DataTable<GwKey>
        rowKey="id"
        loading={myQ.isPending || (me.can_manage && allQ.isPending)}
        error={myQ.error ?? allQ.error}
        onRetry={() => void Promise.all([myQ.refetch(), me.can_manage && allQ.refetch()])}
        dataSource={rows}
        pagination={me.can_manage && pagination(allQ.data?.total)}
        empty={own || me.can_manage ? t("key.noUserKey") : t("key.noUserKeyHint")}
        columns={[
          {
            title: t("key.holder"),
            render: (_, k) => (
              <span>
                <b>{k.name}</b> {k.id === own?.id && <Tag color="blue">{t("nav.me")}</Tag>}
              </span>
            ),
          },
          { title: "Key", width: 170, render: (_, k) => <KeyMasked k={k} /> },
          { title: t("key.privateAccess"), render: (_, k) => <KeyScopes k={k} /> },
          { title: t("common.status"), width: 120, render: (_, k) => <KeyStatusTag k={k} /> },
          { title: t("key.requestedAt"), width: 140, render: (_, k) => toMinute(k.created_at) },
          {
            title: t("common.actions"),
            width: 170,
            render: (_, k) => {
              const isMine = k.id === own?.id;
              return (
                <RowActions
                  items={[
                    canAssign && { key: "assign", label: t("key.assignAccess"), primary: true, onClick: () => setAssigning(k) },
                    isMine && { key: "reset", label: t("common.reset"), primary: true, onClick: () => reset(k) },
                    k.status === "active"
                      ? { key: "block", label: t("common.disable"), danger: true, onClick: () => block(k) }
                      : { key: "unblock", label: t("common.enable"), onClick: () => void unblock(k) },
                    isMine && { key: "delete", label: t("common.delete"), danger: true, onClick: () => del(k) },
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
              {t("key.usableServices")}
            </div>
            <DataTable<GwService>
              inset
              rowKey="name"
              loading={servicesQ.isPending}
              dataSource={services}
              empty={t("key.noServices")}
              columns={[
                {
                  title: t("gateway.service"),
                  render: (_, s) => (
                    <span>
                      {s.display_name} <code className={styles.muted}>{s.name}</code>
                    </span>
                  ),
                },
                {
                  title: t("key.usableTools"),
                  render: (_, s) =>
                    s.my.scope === "tools" ? (
                      s.my.tools.map((t) => (
                        <Tag key={t} style={{ fontFamily: "var(--mono)" }}>
                          {t}
                        </Tag>
                      ))
                    ) : (
                      t("key.allTools", { count: s.active_tool_count })
                    ),
                },
                {
                  title: t("common.source"),
                  width: 90,
                  render: (_, s) => ({ public: t("gateway.public"), all: t("key.serviceLevel"), tools: t("key.toolLevel") })[s.my.scope as "public" | "all" | "tools"],
                },
              ]}
            />
          </div>
          <div>
            <div className={styles.secTitle}>
              {t("key.useInClients")}
            </div>
            <pre className={styles.code}>{clientConfig(me, services.slice(0, 2).map((s) => s.name))}</pre>
            <div className={styles.muted} style={{ fontSize: 12 }}>
              {t("key.addressHint")}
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
              {t("key.savedIt")}
            </Button>
          }
        >
          <Typography.Paragraph copyable={{ text: secret.value }} className={styles.code} style={{ marginBottom: 0 }}>
            {secret.value}
          </Typography.Paragraph>
          <Alert type="warning" showIcon style={{ marginTop: 12 }} message={t("key.onceNote")} />
          <div className={styles.secTitle}>{t("key.useInClients")}</div>
          <pre className={styles.code}>{clientConfig(me, services.slice(0, 2).map((s) => s.name), secret.value)}</pre>
        </Modal>
      )}
    </KeysPage>
  );
}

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
      title: t("key.resetAgentKey"),
      okText: t("common.reset"),
      content: t("key.resetAgentWarning", { name: title(k), masked: k.masked }),
      onOk: () => act.mutateAsync({ id: k.id, action: "reset" }).then(() => message.success(t("key.reset")), fail),
    });
  const block = (k: GwKey) =>
    modal.confirm({
      title: t("key.disableAgentKey"),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      content: t("key.disableAgentWarning", { name: title(k) }),
      onOk: () => act.mutateAsync({ id: k.id, action: "block" }).then(() => message.success(t("common.disabled")), fail),
    });
  const del = (k: GwKey) =>
    modal.confirm({
      title: t("key.deleteAgentKey"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      content: t("key.deleteAgentWarning", { name: title(k), masked: k.masked }),
      onOk: () => remove.mutateAsync(k.id).then(() => message.success(t("common.deleted")), fail),
    });

  return (
    <KeysPage
      title={t("nav.agentKeys")}
      sub={t("key.agentKeyIntro")}
      action={
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
          {t("key.requestForAgent")}
        </Button>
      }
    >
      <ListToolbar>
        <SearchInput value={keyword} onChange={setKeyword} placeholder={t("agent.search")} />
        <Select<GwKey["status"]>
          allowClear
          placeholder={t("common.allStatuses")}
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
        empty={t("key.noAgentKeyMatch")}
        columns={[
          {
            title: t("common.agent"),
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
          { title: t("key.privateAccess"), render: (_, k) => <KeyScopes k={k} /> },
          { title: t("common.status"), width: 120, render: (_, k) => <KeyStatusTag k={k} /> },
          { title: t("key.requestedAt"), width: 140, render: (_, k) => toMinute(k.created_at) },
          {
            title: t("common.actions"),
            width: 130,
            render: (_, k) => (
              <RowActions
                items={[
                  { key: "assign", label: t("key.assignAccess"), primary: true, onClick: () => setAssigning(k) },
                  { key: "reset", label: t("common.reset"), onClick: () => reset(k) },
                  k.status === "active"
                    ? { key: "block", label: t("common.disable"), danger: true, onClick: () => block(k) }
                    : {
                        key: "unblock",
                        label: t("common.enable"),
                        onClick: () =>
                          act.mutate({ id: k.id, action: "unblock" }, { onSuccess: () => message.success(t("common.enabled")), onError: fail }),
                      },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => del(k) },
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

function NewAgentKeyModal({ onClose, onCreated }: { onClose: () => void; onCreated: (k: GwKey) => void }) {
  const { message } = AntdApp.useApp();
  const { createClient } = useGwKeyActions();
  const [keyword, setKeyword] = useState("");
  const agentsQ = useAgentSearch(useDebounced(keyword.trim(), 300));
  const found = agentsQ.data ?? [];
  const takenQ = useGwKeyOptions(
    { key_type: "client", client_code: found.map((a) => a.id), limit: 200 },
    found.length > 0,
  );
  const taken = new Set((takenQ.data ?? []).map((k) => k.client_code));
  const free = takenQ.isPending && found.length ? [] : found.filter((a) => !taken.has(a.id));
  const [agent, setAgent] = useState<(typeof free)[number]>();

  return (
    <Modal
      open
      title={t("key.requestForAgent")}
      okText={t("key.requestAndAssign")}
      okButtonProps={{ disabled: !agent?.digital_employee_uid, loading: createClient.isPending }}
      onCancel={onClose}
      onOk={() =>
        agent?.digital_employee_uid &&
        createClient.mutate(
          { client_type: "Agent", client_code: agent.id, name: agent.name, holder_uid: agent.digital_employee_uid },
          {
            onSuccess: (k) => {
              message.success(t("key.requestedFor", { name: agent.name }));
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
        message={t("key.requestForAgentHint")}
      />
      <FormField
        label={t("common.agent")}
        hint={agent && !agent.digital_employee_uid ? t("key.noEmployee", { name: agent.name }) : t("key.agentListHint")}
      >
        <Select
          showSearch
          style={{ width: "100%" }}
          loading={agentsQ.isFetching || takenQ.isFetching}
          filterOption={false}
          onSearch={setKeyword}
          labelInValue
          value={agent && { value: agent.id, label: agent.name }}
          onChange={(v) => setAgent(free.find((a) => a.id === v.value))}
          placeholder={t("gateway.searchByName")}
          notFoundContent={agentsQ.isPending ? null : t("key.noAgentFound")}
          options={free.map((a) => ({ value: a.id, label: a.name }))}
        />
      </FormField>
    </Modal>
  );
}
