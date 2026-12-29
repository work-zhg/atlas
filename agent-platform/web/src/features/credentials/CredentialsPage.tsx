"use client";

import { copyText, CountFilter, EmptyState, errorText, Icon, ListToolbar, PageHead, Rich } from "@atlas/ui";
import { Alert, App as AntdApp, Button, Dropdown, Input, Modal, Skeleton, Switch, Tag, Typography } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  type Credential,
  type CredentialKind,
  type CredentialSite,
  type OwnerRef,
  type RepoOverview,
  type SharedCredential,
  siteKey,
  useCredentialActions,
  useCredentials,
  useRepoAccounts,
} from "@/api/credentials";

import { PageFrame } from "@/components/PageFrame";
import { relativeTime } from "@/lib/format";

import { CredentialModal } from "./CredentialModal";
import styles from "./credentials.module.css";
import { KIND_ORDER, KINDS } from "./kinds";

type Dialog =
  | { kind: "edit"; type: CredentialKind; editing?: Credential }
  | { kind: "delete"; c: Credential }
  | { kind: "trust"; c: Credential; site: CredentialSite }
  | { kind: "pubkey"; c: Credential }
  | { kind: "account"; instanceId: string; instanceName: string };

export function CredentialsPage({ owner }: { owner: OwnerRef }) {
  const { message } = AntdApp.useApp();
  const listQ = useCredentials(owner);
  const repoQ = useRepoAccounts(owner);
  const actions = useCredentialActions(owner);
  const [filter, setFilter] = useState<CredentialKind | "all">("all");
  const [dialog, setDialog] = useState<Dialog | null>(null);

  const data = listQ.data;
  const list = data?.data ?? [];
  const shown = filter === "all" ? list : list.filter((c) => c.kind === filter);
  const repo = repoQ.data?.enabled ? repoQ.data : undefined;
  const canManage = data?.owner.can_manage ?? false;
  const ownerLabel = owner === "me" ? "" : owner === "shared" ? t("credential.sharedMark") : (data?.owner.name ?? "");

  if (listQ.isLoading) return <Skeleton active style={{ padding: 24 }} />;
  if (listQ.error) {
    return (
      <PageFrame head={<PageHead title={t("credential.title")} />}>
        <Alert
          type="error"
          showIcon
          message={t("credential.loadFailed")}
          description={errorText(listQ.error)}
          action={<Button size="small" onClick={() => void listQ.refetch()}>{t("common.retry")}</Button>}
        />
      </PageFrame>
    );
  }
  if (!data) return null;

  const [title, desc] =
    owner === "me"
      ? [t("nav.myCredentials"), t("credential.mineNote")]
      : owner === "shared"
        ? [t("credential.shared"), t("credential.sharedNote")]
        : [data.owner.name, t("credential.employeeNote")];

  const addMenu = {
    items: KIND_ORDER.map((t) => ({
      key: t,
      icon: <Icon name={KINDS[t].icon} size={15} />,
      label: (
        <div style={{ width: 260, whiteSpace: "normal" }}>
          <div style={{ fontWeight: 600 }}>{KINDS[t].title}</div>
          <div style={{ fontSize: 12, color: "var(--fg-3)" }}>{KINDS[t].desc}</div>
        </div>
      ),
    })),
    onClick: ({ key }: { key: string }) => setDialog({ kind: "edit", type: key as CredentialKind }),
  };

  const addButton = (
    <Dropdown menu={addMenu} trigger={["click"]} placement="bottomRight">
      <Button type="primary" icon={<Icon name="plus" size={14} />}>
        {t("credential.add")}
      </Button>
    </Dropdown>
  );

  const toggle = (c: Credential) =>
    actions.update.mutate(
      { id: c.id, enabled: !c.enabled },
      {
        onSuccess: (x) => message.success(x.enabled ? t("common.enabled") : t("credential.disabledNote")),
        onError: (e) => message.error(errorText(e)),
      },
    );

  const more = (c: Credential) => {
    const items = [
      { key: "edit", icon: <Icon name="pencil" size={14} />, label: t("common.edit") },
      ...(c.kind === "ssh" ? [{ key: "copy", icon: <Icon name="copy" size={14} />, label: t("credential.copyPublicKey") }] : []),
      ...(c.kind === "ssh" && c.source === "generate"
        ? [{ key: "rotate", icon: <Icon name="refresh" size={14} />, label: t("credential.replaceKey") }]
        : []),
      ...(c.kind === "ssh" ? [{ key: "pubkey", icon: <Icon name="upload" size={14} />, label: t("credential.addKeyToSite") }] : []),
      { type: "divider" as const },
      { key: "delete", icon: <Icon name="trash" size={14} />, label: t("common.delete"), danger: true },
    ];
    return {
      items,
      onClick: ({ key }: { key: string }) => {
        if (key === "edit") setDialog({ kind: "edit", type: c.kind, editing: c });
        if (key === "copy" && c.public_key)
          void copyText(c.public_key).then((ok) => (ok ? message.success(t("credential.publicKeyCopied")) : message.error(t("workspace.copyFailed"))));
        if (key === "pubkey") setDialog({ kind: "pubkey", c });
        if (key === "delete") setDialog({ kind: "delete", c });
        if (key === "rotate")
          actions.rotate.mutate(c.id, {
            onSuccess: (x) => {
              const regs = x.registrations.filter((r) => r.state === "registered");
              message.success(
                regs.length
                  ? t("credential.replacedOn", { accounts: regs.map((r) => `@${r.username}`).join(t("common.listSeparator")) })
                  : t("credential.replacedManual"),
              );
            },
            onError: (e) => message.error(errorText(e)),
          });
      },
    };
  };

  return (
    <PageFrame
      head={
        <>
          <PageHead
            title={title}
            tags={owner.startsWith("agent:") && <Tag color="blue">{t("common.digitalEmployee")}</Tag>}
            sub={
              <>
                {desc}
                {data.owner.agent_id && (
                  <>
                    {" "}
                    · <Link href={`/agents/${data.owner.agent_id}`}>{t("credential.openAgent")}</Link>
                  </>
                )}
              </>
            }
            extra={canManage && list.length > 0 && addButton}
          />
          {list.length > 0 && (
            <ListToolbar>
              <CountFilter
                value={filter}
                onChange={setFilter}
                options={[
                  { value: "all", label: t("common.all"), count: list.length },
                  ...KIND_ORDER.map((k) => ({ value: k, label: KINDS[k].title, count: list.filter((c) => c.kind === k).length })),
                ]}
              />
            </ListToolbar>
          )}
        </>
      }
      bodyStyle={{ maxWidth: 1030 }}
    >
      {repo && owner !== "shared" && (
        <RepoStrip
          owner={owner}
          repo={repo}
          onCreate={(instanceId, instanceName) => setDialog({ kind: "account", instanceId, instanceName })}
        />
      )}
      {repoQ.data?.error && (
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          {t("credential.repoDownNote", { error: repoQ.data.error })}
        </Typography.Paragraph>
      )}

      {list.length === 0 ? (
        <EmptyState action={canManage && addButton}>
          {owner === "shared"
            ? t("credential.noShared")
            : t("credential.empty")}
        </EmptyState>
      ) : shown.length === 0 ? (
        <EmptyState>{t("credential.noneOfKind", { kind: filter === "all" ? t("credential.title") : KINDS[filter].title })}</EmptyState>
      ) : (
        <div className={styles.list}>
          {shown.map((c) => (
            <CredentialRow
              key={c.id}
              c={c}
              repo={repo}
              readonly={!canManage}
              onToggle={() => toggle(c)}
              menu={more(c)}
              onTrust={(site) => setDialog({ kind: "trust", c, site })}
              onRetry={(rid) => actions.retry.mutate({ id: c.id, rid }, { onError: (e) => message.error(errorText(e)) })}
            />
          ))}
        </div>
      )}

      {owner === "me" && data.shared.length > 0 && <SharedSection shared={data.shared} filter={filter} />}
      {owner.startsWith("agent:") && (
        <UseSharedSwitch
          on={data.owner.use_shared ?? true}
          pending={actions.setUseShared.isPending}
          onChange={(v) =>
            actions.setUseShared.mutate(v, {
              onSuccess: () => message.success(v ? t("credential.usingShared") : t("credential.notUsingShared")),
              onError: (e) => message.error(errorText(e)),
            })
          }
        />
      )}

      <p className={styles.foot}>
        <Icon name="check" size={12} /> {t("credential.immediateFoot", { note: owner !== "shared" ? t("credential.localCliNote") : "" })}
      </p>

      {dialog?.kind === "edit" && (
        <CredentialModal
          owner={owner}
          ownerLabel={ownerLabel}
          kind={dialog.type}
          editing={dialog.editing}
          existing={list}
          repo={repo}
          onClose={() => setDialog(null)}
          onSaved={(c) => {
            const generated = !dialog.editing && c.kind === "ssh" && c.source === "generate";
            const pending = c.sites.filter((s) => !c.registrations.some((r) => r.instance_id === s.instance_id && r.state === "registered"));
            if (generated && pending.length > 0) setDialog({ kind: "pubkey", c });
            else {
              setDialog(null);
              message.success(dialog.editing ? t("common.saved") : t("service.added"));
            }
          }}
        />
      )}
      {dialog?.kind === "delete" && (
        <DeleteModal
          c={dialog.c}
          shared={owner === "shared"}
          pending={actions.remove.isPending}
          onClose={() => setDialog(null)}
          onOk={() =>
            actions.remove.mutate(dialog.c.id, {
              onSuccess: () => {
                setDialog(null);
                message.success(t("common.deleted"));
              },
              onError: (e) => message.error(errorText(e)),
            })
          }
        />
      )}
      {dialog?.kind === "trust" && (
        <TrustModal
          site={dialog.site}
          pending={actions.acceptHost.isPending}
          onClose={() => setDialog(null)}
          onOk={() =>
            actions.acceptHost.mutate(dialog.site.ssh ?? "", {
              onSuccess: () => {
                setDialog(null);
                message.success(t("credential.trusted"));
              },
              onError: (e) => message.error(errorText(e)),
            })
          }
        />
      )}
      {dialog?.kind === "pubkey" && <PublicKeyModal c={dialog.c} onClose={() => setDialog(null)} />}
      {dialog?.kind === "account" && (
        <CreateAccountModal
          instanceName={dialog.instanceName}
          agentName={data.owner.name}
          pending={actions.createAccount.isPending}
          onClose={() => setDialog(null)}
          onOk={(username) =>
            actions.createAccount.mutate(
              { instance_id: dialog.instanceId, username: username || undefined },
              {
                onSuccess: (r) => {
                  setDialog(null);
                  message.success(
                    r.registration.state === "registered"
                      ? t("credential.accountCreated", { username: r.account.username })
                      : t("credential.accountCreatedKeyFailed", { username: r.account.username, error: r.registration.error ?? "" }),
                  );
                },
                onError: (e) => message.error(errorText(e)),
              },
            )
          }
        />
      )}
    </PageFrame>
  );
}

function usage(c: Credential): React.ReactNode {
  switch (c.kind) {
    case "token":
      return <span>{t("credential.addedOnAccess", { tail: c.tail ? ` · ••••${c.tail}` : "" })}</span>;
    case "password":
      return <span>{t("credential.userAddedOnAccess", { username: c.username })}</span>;
    case "env":
      return (
        <span>
          <span className={styles.code}>${c.name}</span>
          {c.secret ? ` = ••••${c.tail ?? ""}` : ` = ${c.value ?? ""}`}
        </span>
      );
    case "file":
      return (
        <span>
          {t("credential.lines", { count: c.lines ?? 0, note: c.note ? ` · ${c.note}` : "" })}
        </span>
      );
    default:
      return null;
  }
}

function CredentialRow({
  c,
  repo,
  readonly,
  onToggle,
  menu,
  onTrust,
  onRetry,
  shared,
}: {
  c: Credential | SharedCredential;
  repo?: RepoOverview;
  readonly?: boolean;
  onToggle?: () => void;
  menu?: { items: unknown[]; onClick: (e: { key: string }) => void };
  onTrust?: (site: CredentialSite) => void;
  onRetry?: (rid: string) => void;
  shared?: boolean;
}) {
  const ov = "overridden_by" in c ? c.overridden_by : null;
  const partial = "partial" in c && c.partial;
  const tags = [
    <Tag key="t">{KINDS[c.kind].title}</Tag>,
    c.kind === "ssh" && c.source === "generate" ? <Tag key="g">{t("credential.platformGenerated")}</Tag> : null,
    c.kind === "env" && c.secret ? <Tag key="s">{t("credential.secret")}</Tag> : null,
    c.repo ? (
      <Tag key="r" color="purple" title={t("credential.generatedWithAccount")}>
        {t("common.codeRepo")}
      </Tag>
    ) : null,
    shared ? <Tag key="sh" color="blue">{t("credential.sharedMark")}</Tag> : null,
    !c.enabled ? <Tag key="off">{t("common.disabled")}</Tag> : null,
  ];
  const accountOf = (instanceId?: string | null) => repo?.accounts.find((a) => a.instance_id === instanceId);
  return (
    <div className={`${styles.row} ${c.enabled ? "" : styles.off} ${ov && !partial ? styles.overridden : ""}`}>
      <span className={styles.typeIcon}>
        <Icon name={KINDS[c.kind].icon} size={16} />
      </span>
      <div className={styles.grow}>
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
          <span className={`${styles.name} ${c.kind === "env" || c.kind === "file" ? styles.mono : ""}`}>{c.name}</span>
          {tags}
        </div>
        {c.kind === "ssh" && (
          <div className={styles.meta}>
            <span className={styles.mono}>{c.fingerprint}</span> · {c.key_type}
          </div>
        )}
        <div className={styles.use}>
          {c.sites.map((s) =>
            s.changed && c.enabled ? (
              <span key={siteKey(s)} className={`${styles.site} ${styles.siteBad}`}>
                <Icon name="alert" size={12} />
                {t("credential.identityChanged", { name: s.name })}
                {onTrust && (
                  <a style={{ marginLeft: 4, fontWeight: 600 }} onClick={() => onTrust(s)}>
                    {t("credential.check")}
                  </a>
                )}
              </span>
            ) : (
              <span key={siteKey(s)} className={styles.site} title={s.ssh ?? s.hosts.join(t("common.listSeparator"))}>
                <Icon name={s.source === "coderepo" ? "book" : "globe"} size={12} />
                {s.name}
              </span>
            ),
          )}
          {c.registrations.map((r) =>
            r.state === "registered" ? (
              <span key={r.id} className={styles.reg}>
                <Icon name="check" size={12} />
                {t("credential.registeredOn", { username: r.username || accountOf(r.instance_id)?.username })}
              </span>
            ) : (
              <span key={r.id} className={`${styles.reg} ${styles.regBad}`} title={r.error ?? ""}>
                <Icon name="alert" size={12} />
                {r.state === "failed" ? t("credential.registerFailed", { instance: r.instance_name }) : t("credential.waitingRemoval", { instance: r.instance_name })}
                {onRetry && (
                  <a style={{ marginLeft: 4 }} onClick={() => onRetry(r.id)}>
                    {t("common.retry")}
                  </a>
                )}
              </span>
            ),
          )}
          {usage(c)}
        </div>
        <div className={styles.meta} style={{ marginTop: 7 }}>
          {ov
            ? partial
              ? t("credential.partlyOverridden", { name: ov })
              : t("credential.overridden", { name: ov })
            : t("credential.updatedAt", { time: relativeTime(c.updated_at), used: c.last_used_at ? t("credential.lastUsed", { time: relativeTime(c.last_used_at) }) : t("agent.neverUsed") })}
        </div>
      </div>
      {!readonly && onToggle && <Switch size="small" checked={c.enabled} onChange={onToggle} style={{ marginTop: 8 }} />}
      {!readonly && menu && (
        <Dropdown menu={menu as never} trigger={["click"]} placement="bottomRight">
          <Button type="text" size="small" icon={<Icon name="more" size={16} />} />
        </Dropdown>
      )}
    </div>
  );
}

function RepoStrip({
  owner,
  repo,
  onCreate,
}: {
  owner: OwnerRef;
  repo: RepoOverview;
  onCreate: (instanceId: string, instanceName: string) => void;
}) {
  if (owner === "me") {
    return (
      <div className={styles.strip}>
        <span style={{ color: "var(--fg-3)" }}>{t("credential.repoAccounts")}</span>
        {repo.instances.map((i) => {
          const a = repo.accounts.find((x) => x.instance_id === i.id);
          return (
            <span key={i.id} className={styles.site}>
              <Icon name="book" size={12} />
              {i.name} {a ? <b>@{a.username}</b> : <span style={{ color: "var(--fg-4)" }}>{t("credential.notLinked")}</span>}
            </span>
          );
        })}
        {repo.instances.some((i) => !repo.accounts.some((a) => a.instance_id === i.id)) && (
          <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{t("credential.askRepoAdmin")}</span>
        )}
      </div>
    );
  }
  return (
    <div className={`${styles.strip} ${styles.stripCol}`}>
      <div style={{ display: "flex", padding: "2px 0 6px" }}>
        <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
          {t("credential.repoAccounts")}
        </span>
        <span style={{ fontSize: 12, color: "var(--fg-4)" }}>{t("credential.fromRepo")}</span>
      </div>
      {repo.instances.map((i) => {
        const a = repo.accounts.find((x) => x.instance_id === i.id);
        return (
          <div key={i.id} className={styles.stripRow}>
            <Icon name="book" size={14} />
            <b>{i.name}</b>
            {a ? (
              <>
                <span>
                  <b>@{a.username}</b>
                </span>
                {a.external && <Tag title={t("credential.externalUserNote")}>{t("credential.externalUser")}</Tag>}
                <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
                  {t("credential.projectOnlyNote")}
                </span>
              </>
            ) : i.can_create ? (
              <>
                <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
                  {t("credential.noAccountNote")}
                </span>
                <Button size="small" type="primary" disabled={!i.healthy} onClick={() => onCreate(i.id, i.name)}>
                  {t("credential.createAccount")}
                </Button>
              </>
            ) : (
              <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
                {t("credential.cantCreateAccount")}
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

function SharedSection({ shared, filter }: { shared: SharedCredential[]; filter: CredentialKind | "all" }) {
  const shown = filter === "all" ? shared : shared.filter((c) => c.kind === filter);
  if (shown.length === 0) return null;
  return (
    <>
      <div className={styles.sectionHead}>
        <h3>{t("credential.shared")}</h3>
        <span style={{ fontSize: 13, color: "var(--fg-3)" }}>{t("credential.sharedByAdmin")}</span>
      </div>
      <div className={styles.list}>
        {shown.map((c) => (
          <CredentialRow key={c.id} c={c} readonly shared />
        ))}
      </div>
    </>
  );
}

function UseSharedSwitch({ on, pending, onChange }: { on: boolean; pending: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className={styles.inherit}>
      <div style={{ display: "flex", alignItems: "center" }}>
        <b className={styles.grow} style={{ fontSize: 13.5 }}>
          {t("credential.useShared")}
        </b>
        <Switch checked={on} loading={pending} onChange={onChange} />
      </div>
      <div style={{ marginTop: 4, fontSize: 13, color: "var(--fg-3)" }}>
        {on ? t("credential.useSharedHint") : t("credential.dontUseShared")}
      </div>
    </div>
  );
}

function DeleteModal({
  c,
  shared,
  pending,
  onClose,
  onOk,
}: {
  c: Credential;
  shared: boolean;
  pending: boolean;
  onClose: () => void;
  onOk: () => void;
}) {
  const names = c.sites.map((s) => s.name).join(t("common.listSeparator"));
  const regs = c.registrations.filter((r) => r.state === "registered");
  return (
    <Modal
      open
      title={t("common.confirmDelete", { name: c.name })}
      okText={t("common.delete")}
      okButtonProps={{ danger: true }}
      cancelText={t("common.cancel")}
      confirmLoading={pending}
      onCancel={onClose}
      onOk={onOk}
    >
      {c.kind === "ssh" && (
        <>
          <p>{t("credential.deleteSshNote", { names })}</p>
          {regs.length > 0 && <p>{t("credential.deleteRegisteredNote", { accounts: regs.map((r) => `@${r.username}`).join(t("common.listSeparator")) })}</p>}
          <p style={{ color: "var(--fg-3)", fontSize: 13 }}>
            {c.source === "generate" ? t("credential.deleteOthersNote") : t("credential.localKeySafe")}
          </p>
        </>
      )}
      {(c.kind === "token" || c.kind === "password") && (
        <>
          <p>{t("credential.deleteTokenNote", { names })}</p>
          <p style={{ color: "var(--fg-3)", fontSize: 13 }}>{t("credential.revokeOnSite")}</p>
        </>
      )}
      {(c.kind === "env" || c.kind === "file") && (
        <p>
          <Rich>{t.rich("credential.deleteEnvNote", { name: <span className={styles.code}>{c.kind === "env" ? `$${c.name}` : c.name}</span> })}</Rich>
        </p>
      )}
      {shared && <p style={{ color: "var(--fg-3)", fontSize: 13 }}>{t("credential.deleteSharedNote")}</p>}
    </Modal>
  );
}

function TrustModal({
  site,
  pending,
  onClose,
  onOk,
}: {
  site: CredentialSite;
  pending: boolean;
  onClose: () => void;
  onOk: () => void;
}) {
  return (
    <Modal
      open
      title={t("credential.identityChanged", { name: site.name })}
      okText={t("credential.trustNew")}
      cancelText={t("credential.notNow")}
      confirmLoading={pending}
      onCancel={onClose}
      onOk={onOk}
    >
      <p>
        <Rich>{t.rich("credential.mismatchNote", { ssh: <b>{site.ssh}</b> })}</Rich>
      </p>
      <ul style={{ margin: "10px 0", paddingLeft: 20, color: "var(--fg-2)" }}>
        <li>{t("credential.mismatchKnown")}</li>
        <li>{t("credential.mismatchUnsure")}</li>
      </ul>
      <details>
        <summary style={{ cursor: "pointer", color: "var(--fg-3)", fontSize: 13 }}>{t("credential.technicalDetails")}</summary>
        <div style={{ display: "grid", gridTemplateColumns: "60px 1fr", gap: "6px 10px", marginTop: 8, fontSize: 12 }}>
          <span style={{ color: "var(--fg-3)" }}>{t("credential.lastTime")}</span>
          <span className={styles.mono}>{site.fingerprints.join("\n") || "—"}</span>
          <span style={{ color: "var(--fg-3)" }}>{t("credential.thisTime")}</span>
          <span className={styles.mono}>{site.pending.join("\n") || "—"}</span>
        </div>
      </details>
    </Modal>
  );
}

function PublicKeyModal({ c, onClose }: { c: Credential; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const done = (s: CredentialSite) => c.registrations.some((r) => r.instance_id === s.instance_id && r.state === "registered");
  const allDone = c.sites.every(done);
  return (
    <Modal
      open
      title={allDone ? t("credential.generatedAndRegistered") : t("credential.addKeyToSite")}
      footer={
        <Button type="primary" onClick={onClose}>
          {t("device.done")}
        </Button>
      }
      onCancel={onClose}
    >
      {!allDone && <p style={{ marginBottom: 10 }}>{t("credential.addYourself")}</p>}
      <div className={styles.pubbox}>{c.public_key}</div>
      <div style={{ margin: "10px 0 16px" }}>
        <Button
          size="small"
          icon={<Icon name="copy" size={13} />}
          onClick={() =>
            void copyText(c.public_key ?? "").then((ok) => (ok ? message.success(t("credential.publicKeyCopied")) : message.error(t("workspace.copyFailed"))))
          }
        >
          {t("credential.copyPublicKey")}
        </Button>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {c.sites.map((s) => (
          <div key={siteKey(s)} style={{ display: "flex", alignItems: "center", gap: 10, border: "1px solid var(--line)", borderRadius: 10, padding: "9px 12px" }}>
            <b className={styles.grow}>{s.name}</b>
            {done(s) ? (
              <span className={styles.reg}>
                <Icon name="check" size={12} />
                {t("credential.registered")}
              </span>
            ) : s.add_key_url ? (
              <a href={s.add_key_url} target="_blank" rel="noopener noreferrer">
                {t("credential.goAdd")}
              </a>
            ) : (
              <span style={{ fontSize: 13, color: "var(--fg-3)" }}>{t("credential.addSshKeyHint")}</span>
            )}
          </div>
        ))}
      </div>
    </Modal>
  );
}

function CreateAccountModal({
  instanceName,
  agentName,
  pending,
  onClose,
  onOk,
}: {
  instanceName: string;
  agentName: string;
  pending: boolean;
  onClose: () => void;
  onOk: (username: string) => void;
}) {
  const [name, setName] = useState("");
  const hint = useMemo(() => (name.trim() ? `@${name.trim()}` : t("credential.usernameAuto")), [name]);
  return (
    <Modal
      open
      title={t("credential.createAccountFor", { name: agentName, instance: instanceName })}
      okText={t("common.create")}
      cancelText={t("common.cancel")}
      confirmLoading={pending}
      onCancel={onClose}
      onOk={() => onOk(name.trim())}
    >
      <div className={styles.field}>
        <span className={styles.label}>{t("common.username")}</span>
        <Input style={{ width: 320 }} value={name} placeholder={t("credential.usernameExample")} onChange={(e) => setName(e.target.value)} />
        <div className={styles.help}>{hint}</div>
      </div>
      <Typography.Paragraph type="secondary" style={{ fontSize: 13 }}>
        {t("credential.createAccountNote")}
      </Typography.Paragraph>
    </Modal>
  );
}
