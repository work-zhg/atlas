"use client";

import { DataTable, errorText, Icon, Rich, RowActions } from "@atlas/ui";
import { Alert, App as AntdApp, Button, Checkbox, Empty, Modal, Radio, Select, Skeleton, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import {
  type GwKey,
  type GwKeyGrant,
  type GwKeyRef,
  type GwService,
  type GwServiceDetail,
  type GwServiceScope,
  type GwToolBrief,
  GW_KEY_STATUS,
  useGwGrantActions,
  useGwGrants,
  useGwKeyActions,
  useGwKeyGrants,
  useGwServiceTools,
  useGwServices,
  useGwUsers,
} from "@/api/mcp-gateway";
import styles from "./catalog.module.css";
import { KeySelect } from "./KeySelect";
import { EffectTag, FormField, KindTag } from "./McpForms";

type Scope = "all" | "tools";

function KeyCell({ k }: { k: GwKeyRef }) {
  return (
    <div>
      <b>{k.name || k.client_code}</b> <Tag>{k.key_type === "user" ? t("gateway.userKey") : t("nav.agentKeys")}</Tag>
    </div>
  );
}

function ScopeCell({ scope, tools }: { scope: Scope; tools: string[] }) {
  if (scope === "all") return <span><Rich>{t.rich("grant.allToolsWithNew", { span: (said) => <span className={styles.muted}>{said}</span> })}</Rich></span>;
  return (
    <span>
      {tools.map((t) => (
        <Tag key={t} style={{ fontFamily: "var(--mono)" }}>
          {t}
        </Tag>
      ))}
    </span>
  );
}

function ToolChecks({ tools, value, onChange }: { tools: GwToolBrief[]; value: string[]; onChange: (v: string[]) => void }) {
  return (
    <Checkbox.Group
      style={{ display: "grid", gap: 6, maxHeight: 260, overflowY: "auto", marginTop: 8 }}
      value={value}
      onChange={(v) => onChange(v as string[])}
    >
      {tools.map((tool) => (
        <Checkbox key={tool.name} value={tool.name}>
          <code>{tool.name}</code> {tool.effect !== "read" && <EffectTag effect={tool.effect} />}
          {tool.status === "disabled" && <Tag>{t("common.disabled")}</Tag>}
          <span className={styles.muted} style={{ fontSize: 12 }}>
            {tool.description}
          </span>
        </Checkbox>
      ))}
    </Checkbox.Group>
  );
}

export function ServiceGrants({ service: s }: { service: GwServiceDetail }) {
  const { modal, message } = AntdApp.useApp();
  const grantsQ = useGwGrants(s.name, s.can_assign || s.can_manage);
  const actions = useGwGrantActions(s.name);
  const [editing, setEditing] = useState<GwKeyGrant | "new">();
  const [addingOwner, setAddingOwner] = useState(false);
  const g = grantsQ.data;
  const pub = s.visibility === "public";

  if (grantsQ.error) return <Alert type="error" showIcon message={errorText(grantsQ.error)} />;
  if (!g) return <Skeleton active paragraph={{ rows: 4 }} />;

  const revoke = (x: GwKeyGrant) =>
    modal.confirm({
      title: t("grant.revokeTitle"),
      okText: t("grant.revoke"),
      okButtonProps: { danger: true },
      content: t("grant.revokeWarning", { name: x.key.name || x.key.client_code, service: s.display_name }),
      onOk: () => actions.revoke.mutateAsync(x.key.id).then(() => message.success(t("grant.revoked")), (e: Error) => message.error(errorText(e))),
    });
  const removeOwner = (userId: string, name: string) =>
    modal.confirm({
      title: t("grant.removeOwner"),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      content: t("grant.removeOwnerWarning", { name }),
      onOk: () => actions.removeOwner.mutateAsync(userId).then(() => message.success(t("common.removed")), (e: Error) => message.error(errorText(e))),
    });

  return (
    <>
      {pub ? (
        <p className={styles.muted} style={{ margin: "0 0 16px" }}>
          {t("grant.publicNote")}
        </p>
      ) : (
        <>
          <div className={styles.secTitle}>
            {t("grant.authorized")}
            <span style={{ flex: 1 }} />
            {s.can_assign ? (
              <Button size="small" type="primary" icon={<Icon name="plus" size={13} />} onClick={() => setEditing("new")}>
                {t("grant.authorizeKey")}
              </Button>
            ) : (
              <span className={styles.muted}>{t("grant.notOwner")}</span>
            )}
          </div>
          <DataTable<GwKeyGrant>
            inset
            rowKey={(x) => x.key.id}
            dataSource={g.keys}
            empty={t("grant.empty")}
            columns={[
              { title: "API Key", render: (_, x) => <KeyCell k={x.key} /> },
              {
                title: t("common.status"),
                width: 90,
                render: (_, x) => <Tag color={GW_KEY_STATUS[x.key.status].color}>{GW_KEY_STATUS[x.key.status].label}</Tag>,
              },
              { title: t("common.scope"), render: (_, x) => <ScopeCell scope={x.scope} tools={x.tools} /> },
              {
                title: "",
                width: 110,
                render: (_, x) => (
                  <RowActions
                    items={[
                      s.can_assign && { key: "edit", label: t("change.modified"), primary: true, onClick: () => setEditing(x) },
                      s.can_assign && { key: "revoke", label: t("grant.revoke"), danger: true, onClick: () => revoke(x) },
                    ]}
                  />
                ),
              },
            ]}
          />
          <p className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
            {t("grant.delayNote")}
          </p>
        </>
      )}
      <div className={styles.secTitle}>
        <Rich>{t.rich("grant.owners", { span: (said) => <span className={styles.muted}>{said}</span> })}</Rich>
        <span style={{ flex: 1 }} />
        {s.can_assign && (
          <Button size="small" icon={<Icon name="plus" size={13} />} onClick={() => setAddingOwner(true)}>
            {t("grant.addOwner")}
          </Button>
        )}
      </div>
      <DataTable
        inset
        rowKey="user_id"
        dataSource={g.owners}
        empty={t("grant.noOwners")}
        columns={[
          { title: t("common.user"), dataIndex: "name", render: (v: string, o) => v || o.user_id },
          {
            title: "",
            width: 80,
            render: (_, o) => (
              <RowActions
                items={[s.can_assign && { key: "remove", label: t("common.remove"), danger: true, onClick: () => removeOwner(o.user_id, o.name || o.user_id) }]}
              />
            ),
          },
        ]}
      />
      <p className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
        {t("grant.ownerNote")}
      </p>
      {editing && <KeyGrantModal service={s} editing={editing === "new" ? null : editing} granted={g.keys} onClose={() => setEditing(undefined)} />}
      {addingOwner && <OwnerModal service={s} owners={g.owners.map((o) => o.user_id)} onClose={() => setAddingOwner(false)} />}
    </>
  );
}

function KeyGrantModal({
  service: s,
  editing,
  granted,
  onClose,
}: {
  service: GwServiceDetail;
  editing: GwKeyGrant | null;
  granted: GwKeyGrant[];
  onClose: () => void;
}) {
  const { message } = AntdApp.useApp();
  const actions = useGwGrantActions(s.name);
  const [key, setKey] = useState<GwKeyRef | undefined>(editing?.key);
  const keyId = key?.id;
  const [scope, setScope] = useState<Scope>(editing?.scope ?? "all");
  const [tools, setTools] = useState<string[]>(editing?.tools ?? []);
  const old = granted.find((x) => x.key.id === keyId);

  return (
    <Modal
      open
      width={720}
      title={editing ? t("grant.edit") : t("grant.authorizeKeyFor", { service: s.display_name })}
      okText={t("common.save")}
      okButtonProps={{ disabled: !keyId || (scope === "tools" && !tools.length), loading: actions.set.isPending }}
      onCancel={onClose}
      onOk={() =>
        keyId &&
        actions.set.mutate(
          { key_id: keyId, scope, tools: scope === "tools" ? tools : [] },
          {
            onSuccess: () => {
              message.success(t("grant.saved"));
              onClose();
            },
            onError: (e) => message.error(errorText(e)),
          },
        )
      }
    >
      <FormField label={t("nav.services")}>
        <span>
          {s.display_name} <code>{s.name}</code>
        </span>
      </FormField>
      <FormField label="API Key" hint={!editing && old ? t("grant.replaceNote") : undefined}>
        {editing ? (
          <KeyCell k={editing.key} />
        ) : (
          <KeySelect
            value={key}
            onChange={(k) => {
              setKey(k);
              const had = granted.find((x) => x.key.id === k.id);
              setScope(had?.scope ?? "all");
              setTools(had?.tools ?? []);
            }}
          />
        )}
      </FormField>
      <FormField label={t("common.scope")}>
        <Radio.Group value={scope} onChange={(e) => setScope(e.target.value)}>
          <Radio value="all">{t("grant.allTools")}</Radio>
          <Radio value="tools">{t("grant.specificTools")}</Radio>
        </Radio.Group>
        {scope === "tools" && <ToolChecks tools={s.tools} value={tools} onChange={setTools} />}
      </FormField>
    </Modal>
  );
}

function OwnerModal({ service: s, owners, onClose }: { service: GwServiceDetail; owners: string[]; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const actions = useGwGrantActions(s.name);
  const [q, setQ] = useState("");
  const [userId, setUserId] = useState<string>();
  const usersQ = useGwUsers(q);
  return (
    <Modal
      open
      title={t("grant.addOwnerFor", { service: s.display_name })}
      okText={t("common.add")}
      okButtonProps={{ disabled: !userId, loading: actions.addOwner.isPending }}
      onCancel={onClose}
      onOk={() =>
        userId &&
        actions.addOwner.mutate(userId, {
          onSuccess: () => {
            message.success(t("grant.ownerAdded"));
            onClose();
          },
          onError: (e) => message.error(errorText(e)),
        })
      }
    >
      <FormField label={t("common.user")} hint={t("grant.ownerHint")}>
        <Select
          showSearch
          style={{ width: "100%" }}
          placeholder={t("grant.searchPerson")}
          filterOption={false}
          onSearch={setQ}
          value={userId}
          onChange={setUserId}
          loading={usersQ.isFetching}
          notFoundContent={q ? t("common.nothingFound") : null}
          options={(usersQ.data ?? [])
            .filter((u) => !owners.includes(u.id))
            .map((u) => ({ value: u.id, label: `${u.name}${u.account ? t("grant.accountOf", { account: u.account }) : ""}` }))}
        />
      </FormField>
    </Modal>
  );
}

interface Draft {
  on: boolean;
  scope: Scope;
  tools: string[];
}

const sameDraft = (a: Draft, b: GwServiceScope | undefined) =>
  a.on ? !!b && a.scope === b.scope && (a.scope === "all" || [...a.tools].sort().join() === [...b.tools].sort().join()) : !b;

export function AssignModal({ k, onClose }: { k: GwKey; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const servicesQ = useGwServices();
  const currentQ = useGwKeyGrants(k.id);
  const toolsQ = useGwServiceTools();
  const { setGrants } = useGwKeyActions();
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const priv = (servicesQ.data ?? []).filter((s) => s.visibility === "private");
  const pubs = (servicesQ.data ?? []).filter((s) => s.visibility === "public" && s.enabled);
  const current = new Map((currentQ.data ?? []).map((g) => [g.service, g]));
  const draftOf = (s: GwService): Draft => {
    const g = current.get(s.name);
    return drafts[s.name] ?? { on: !!g, scope: g?.scope ?? "all", tools: g?.tools ?? [] };
  };
  const set = (s: GwService, patch: Partial<Draft>) => setDrafts({ ...drafts, [s.name]: { ...draftOf(s), ...patch } });

  const save = () => {
    const changed = priv.filter((s) => s.my.owner && drafts[s.name] && !sameDraft(draftOf(s), current.get(s.name)));
    const empty = changed.find((s) => draftOf(s).on && draftOf(s).scope === "tools" && !draftOf(s).tools.length);
    if (empty) {
      message.error(t("grant.pickOneTool", { service: empty.display_name }));
      return;
    }
    if (!changed.length) {
      onClose();
      return;
    }
    setGrants.mutate(
      {
        id: k.id,
        grants: changed.map((s) => {
          const d = draftOf(s);
          return { service: s.name, scope: d.on ? d.scope : "none", tools: d.on && d.scope === "tools" ? d.tools : [] };
        }),
      },
      {
        onSuccess: () => {
          message.success(t("grant.updatedCount", { count: changed.length }));
          onClose();
        },
        onError: (e) => message.error(errorText(e)),
      },
    );
  };

  return (
    <Modal
      open
      width={760}
      title={t("grant.assignFor", { name: k.name || k.client_code })}
      okText={t("common.save")}
      okButtonProps={{ loading: setGrants.isPending, disabled: currentQ.isPending }}
      onCancel={onClose}
      onOk={save}
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message={t("grant.publicServices", { names: pubs.map((s) => s.display_name).join(t("common.listSeparator")) || t("grant.noneListed") })}
      />
      {(servicesQ.isPending || currentQ.isPending) && <Skeleton active paragraph={{ rows: 4 }} />}
      {currentQ.error && <Alert type="error" showIcon message={errorText(currentQ.error, t("grant.loadFailed"))} />}
      {currentQ.data && !priv.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("grant.noPrivate")} />}
      {currentQ.data &&
        priv.map((s) => {
          const d = draftOf(s);
          const can = s.my.owner;
          return (
            <div key={s.name} style={{ borderBottom: "1px solid var(--line)", padding: "8px 0" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <Checkbox checked={d.on} disabled={!can} onChange={(e) => set(s, { on: e.target.checked })}>
                  <b>{s.display_name}</b>
                </Checkbox>
                <code className={styles.muted}>{s.name}</code>
                <KindTag kind={s.kind} />
                {!s.enabled && <Tag>{t("common.disabled")}</Tag>}
                {!can && <span className={styles.muted} style={{ fontSize: 12 }}>{t("grant.notOwner")}</span>}
              </div>
              {d.on && (
                <div style={{ paddingLeft: 24, marginTop: 6 }}>
                  <Radio.Group value={d.scope} disabled={!can} onChange={(e) => set(s, { scope: e.target.value })}>
                    <Radio value="all">{t("grant.allTools")}</Radio>
                    <Radio value="tools">{t("grant.specificTools")}</Radio>
                  </Radio.Group>
                  {d.scope === "tools" && <ServiceToolChecks tools={toolsQ.data?.[s.name]} disabled={!can} value={d.tools} onChange={(tools) => set(s, { tools })} />}
                </div>
              )}
            </div>
          );
        })}
      <p className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
        {t("grant.keyUnchanged")}
      </p>
    </Modal>
  );
}

function ServiceToolChecks({
  tools,
  disabled,
  value,
  onChange,
}: {
  tools: GwToolBrief[] | undefined;
  disabled: boolean;
  value: string[];
  onChange: (v: string[]) => void;
}) {
  if (!tools) return <Skeleton active paragraph={{ rows: 2 }} title={false} />;
  if (disabled)
    return (
      <div style={{ marginTop: 6 }}>
        {value.map((t) => (
          <Tag key={t} style={{ fontFamily: "var(--mono)" }}>
            {t}
          </Tag>
        ))}
      </div>
    );
  return <ToolChecks tools={tools} value={value} onChange={onChange} />;
}

export function KeyScopes({ k }: { k: GwKey }) {
  if (!k.grants.length) return <span className={styles.muted}>{t("grant.onlyPublic")}</span>;
  return (
    <span>
      {k.grants.map((g) => (
        <Tag key={g.service} style={{ fontFamily: "var(--mono)" }} title={g.scope === "tools" ? g.tools.join(t("common.listSeparator")) : t("grant.allTools")}>
          {g.service} · {g.scope === "all" ? t("common.all") : t("gateway.toolCount", { count: g.tools.length })}
        </Tag>
      ))}
    </span>
  );
}
