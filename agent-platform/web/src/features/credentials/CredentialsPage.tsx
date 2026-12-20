"use client";

/**
 * 凭据管理（c4-model/agent/credentials/design-credentials.html；原型 credentials.html 第四版）。
 *
 * 一个主体一页：我的凭据、数字员工的凭据、共享凭据，共用同一套列表、筛选、添加弹窗，只有权限和顶部
 * 信息不同。
 *
 *   顶部     代码仓库账号（现问 coderepo）：我的只读；数字员工没有账号时一键创建
 *   列表     五种类型，按类型筛；开关 = 启用 / 停用；更多 = 编辑、复制公钥、更换密钥、登记、删除
 *   下面     我的：只读列出共享凭据，被同一个位置的覆盖了就划掉；数字员工：「使用共享凭据」开关
 *
 * ★ 修改下一轮对话起生效；原文不回显。
 */
import { App as AntdApp, Button, Dropdown, Input, Modal, Segmented, Skeleton, Switch, Tag, Typography } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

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
import { copyText } from "@atlas/chat-ui/src/lib/clipboard";

import { Icon } from "@/components/Icon";
import { relativeTime } from "@/lib/format";
import pageStyles from "@/features/agents/agents.module.css";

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
  const ownerLabel = owner === "me" ? "" : owner === "shared" ? "共享" : (data?.owner.name ?? "");

  if (listQ.isLoading) return <Skeleton active style={{ padding: 24 }} />;
  if (listQ.error) {
    return (
      <div className={pageStyles.page}>
        <div className={pageStyles.body}>
          <Typography.Text type="danger">{listQ.error.message}</Typography.Text>
        </div>
      </div>
    );
  }
  if (!data) return null;

  const [title, desc] =
    owner === "me"
      ? ["我的凭据", "以你的身份运行的智能体会用这些凭据。"]
      : owner === "shared"
        ? ["共享凭据", "所有智能体都能用（数字员工可以选择不用）。个人或数字员工有同名的，用它们自己的。"]
        : [data.owner.name, "以这个数字员工的身份运行，所有使用者共用这些凭据。"];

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

  const toggle = (c: Credential) =>
    actions.update.mutate(
      { id: c.id, enabled: !c.enabled },
      {
        onSuccess: (x) => message.success(x.enabled ? "已启用" : "已停用，智能体暂时不会用它"),
        onError: (e) => message.error(e.message),
      },
    );

  const more = (c: Credential) => {
    const items = [
      { key: "edit", icon: <Icon name="pencil" size={14} />, label: "编辑" },
      ...(c.kind === "ssh" ? [{ key: "copy", icon: <Icon name="copy" size={14} />, label: "复制公钥" }] : []),
      ...(c.kind === "ssh" && c.source === "generate"
        ? [{ key: "rotate", icon: <Icon name="refresh" size={14} />, label: "更换密钥" }]
        : []),
      ...(c.kind === "ssh" ? [{ key: "pubkey", icon: <Icon name="upload" size={14} />, label: "把公钥加到网站上" }] : []),
      { type: "divider" as const },
      { key: "delete", icon: <Icon name="trash" size={14} />, label: "删除", danger: true },
    ];
    return {
      items,
      onClick: ({ key }: { key: string }) => {
        if (key === "edit") setDialog({ kind: "edit", type: c.kind, editing: c });
        if (key === "copy" && c.public_key)
          void copyText(c.public_key).then((ok) => (ok ? message.success("已复制公钥") : message.error("复制失败，请手动复制")));
        if (key === "pubkey") setDialog({ kind: "pubkey", c });
        if (key === "delete") setDialog({ kind: "delete", c });
        if (key === "rotate")
          actions.rotate.mutate(c.id, {
            onSuccess: (x) => {
              const regs = x.registrations.filter((r) => r.state === "registered");
              message.success(
                regs.length
                  ? `已更换，${regs.map((r) => `@${r.username}`).join("、")} 上的公钥已替换`
                  : "已更换，记得把新公钥加到网站上",
              );
            },
            onError: (e) => message.error(e.message),
          });
      },
    };
  };

  return (
    <div className={pageStyles.page}>
      <div className={pageStyles.body}>
        <div className={styles.page}>
          <div className={styles.head}>
            <div className={styles.grow}>
              <h1>
                {title}
                {owner.startsWith("agent:") && (
                  <Tag color="blue" style={{ marginLeft: 8, verticalAlign: 3 }}>
                    数字员工
                  </Tag>
                )}
              </h1>
              <p>
                {desc}
                {data.owner.agent_id && (
                  <>
                    {" "}
                    · <Link href={`/agents/${data.owner.agent_id}`}>打开智能体</Link>
                  </>
                )}
              </p>
            </div>
            {canManage && list.length > 0 && (
              <Dropdown menu={addMenu} trigger={["click"]} placement="bottomRight">
                <Button type="primary" icon={<Icon name="plus" size={14} />}>
                  添加凭据
                </Button>
              </Dropdown>
            )}
          </div>

          {repo && owner !== "shared" && (
            <RepoStrip
              owner={owner}
              repo={repo}
              onCreate={(instanceId, instanceName) => setDialog({ kind: "account", instanceId, instanceName })}
            />
          )}
          {repoQ.data?.error && (
            <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
              代码仓库暂时连不上（{repoQ.data.error}）：凭据照常管理
            </Typography.Paragraph>
          )}

          {list.length === 0 ? (
            <div className={styles.list}>
              <div className={styles.empty}>
                <Icon name="key" size={28} />
                <h3 style={{ margin: "10px 0 4px", color: "var(--fg)" }}>还没有凭据</h3>
                <p style={{ margin: 0, fontSize: 13 }}>
                  {owner === "shared"
                    ? "在这里配的凭据，所有智能体都能用"
                    : "访问代码仓库、私服、内部接口时需要的密钥、令牌和配置"}
                </p>
                {canManage && (
                  <Dropdown menu={addMenu} trigger={["click"]}>
                    <Button type="primary" style={{ marginTop: 14 }} icon={<Icon name="plus" size={14} />}>
                      添加凭据
                    </Button>
                  </Dropdown>
                )}
              </div>
            </div>
          ) : (
            <>
              <Segmented
                style={{ marginBottom: 12 }}
                value={filter}
                onChange={(v) => setFilter(v as typeof filter)}
                options={[
                  { value: "all", label: `全部 ${list.length}` },
                  ...KIND_ORDER.map((t) => ({
                    value: t,
                    label: `${KINDS[t].title} ${list.filter((c) => c.kind === t).length}`,
                  })),
                ]}
              />
              {shown.length === 0 ? (
                <div className={styles.list}>
                  <div className={styles.empty} style={{ padding: 28 }}>
                    没有{filter === "all" ? "凭据" : KINDS[filter].title}
                  </div>
                </div>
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
                      onRetry={(rid) =>
                        actions.retry.mutate(
                          { id: c.id, rid },
                          { onError: (e) => message.error(e.message) },
                        )
                      }
                    />
                  ))}
                </div>
              )}
            </>
          )}

          {owner === "me" && data.shared.length > 0 && <SharedSection shared={data.shared} filter={filter} />}
          {owner.startsWith("agent:") && (
            <UseSharedSwitch
              on={data.owner.use_shared ?? true}
              pending={actions.setUseShared.isPending}
              onChange={(v) =>
                actions.setUseShared.mutate(v, {
                  onSuccess: () => message.success(v ? "已使用共享凭据" : "这个数字员工不再使用共享凭据"),
                  onError: (e) => message.error(e.message),
                })
              }
            />
          )}

          <p className={styles.foot}>
            <Icon name="check" size={12} /> 修改立即生效：下一轮对话起使用
            {owner !== "shared" && "。本机 CLI 智能体用你电脑自己的凭据，不用这里的"}
          </p>
        </div>
      </div>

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
              message.success(dialog.editing ? "已保存" : "已添加");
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
                message.success("已删除");
              },
              onError: (e) => message.error(e.message),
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
                message.success("已信任新身份，智能体恢复访问");
              },
              onError: (e) => message.error(e.message),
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
                      ? `已创建 @${r.account.username}，去代码仓库把它加进项目`
                      : `已创建 @${r.account.username}，公钥登记失败：${r.registration.error ?? ""}（在密钥上重试）`,
                  );
                },
                onError: (e) => message.error(e.message),
              },
            )
          }
        />
      )}
    </div>
  );
}

// ───────────────────────────────────────────── 一行


function usage(c: Credential): React.ReactNode {
  switch (c.kind) {
    case "token":
      return <span>访问时自动带上{c.tail ? ` · ••••${c.tail}` : ""}</span>;
    case "password":
      return <span>用户 {c.username} · 访问时自动带上</span>;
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
          {c.lines ?? 0} 行{c.note ? ` · ${c.note}` : ""}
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
    c.kind === "ssh" && c.source === "generate" ? <Tag key="g">平台生成</Tag> : null,
    c.kind === "env" && c.secret ? <Tag key="s">机密</Tag> : null,
    c.repo ? (
      <Tag key="r" color="purple" title="为数字员工创建代码仓库账号时一起生成">
        代码仓库
      </Tag>
    ) : null,
    shared ? <Tag key="sh" color="blue">共享</Tag> : null,
    !c.enabled ? <Tag key="off">已停用</Tag> : null,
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
                {s.name} 的身份变了
                {onTrust && (
                  <a style={{ marginLeft: 4, fontWeight: 600 }} onClick={() => onTrust(s)}>
                    核对
                  </a>
                )}
              </span>
            ) : (
              <span key={siteKey(s)} className={styles.site} title={s.ssh ?? s.hosts.join("、")}>
                <Icon name={s.source === "coderepo" ? "book" : "globe"} size={12} />
                {s.name}
              </span>
            ),
          )}
          {c.registrations.map((r) =>
            r.state === "registered" ? (
              <span key={r.id} className={styles.reg}>
                <Icon name="check" size={12} />
                已登记到 @{r.username || accountOf(r.instance_id)?.username}
              </span>
            ) : (
              <span key={r.id} className={`${styles.reg} ${styles.regBad}`} title={r.error ?? ""}>
                <Icon name="alert" size={12} />
                {r.state === "failed" ? `登记到 ${r.instance_name} 失败` : `等待从 ${r.instance_name} 删除`}
                {onRetry && (
                  <a style={{ marginLeft: 4 }} onClick={() => onRetry(r.id)}>
                    重试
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
              ? `部分网站被「${ov}」覆盖`
              : `被「${ov}」覆盖`
            : `更新于 ${relativeTime(c.updated_at)} · ${c.last_used_at ? `最近使用 ${relativeTime(c.last_used_at)}` : "还没用过"}`}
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

// ───────────────────────────────────────────── 代码仓库账号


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
        <span style={{ color: "var(--fg-3)" }}>代码仓库账号</span>
        {repo.instances.map((i) => {
          const a = repo.accounts.find((x) => x.instance_id === i.id);
          return (
            <span key={i.id} className={styles.site}>
              <Icon name="book" size={12} />
              {i.name} {a ? <b>@{a.username}</b> : <span style={{ color: "var(--fg-4)" }}>未关联</span>}
            </span>
          );
        })}
        {repo.instances.some((i) => !repo.accounts.some((a) => a.instance_id === i.id)) && (
          <span style={{ fontSize: 12, color: "var(--fg-3)" }}>没有账号找代码仓库管理员</span>
        )}
      </div>
    );
  }
  return (
    <div className={`${styles.strip} ${styles.stripCol}`}>
      <div style={{ display: "flex", padding: "2px 0 6px" }}>
        <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
          代码仓库账号
        </span>
        <span style={{ fontSize: 12, color: "var(--fg-4)" }}>数据来自代码仓库</span>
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
                {a.external && <Tag title="只能看到被明确授权的项目">外部用户</Tag>}
                <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
                  只能访问被加进去的项目：去代码仓库把它加进项目
                </span>
              </>
            ) : i.can_create ? (
              <>
                <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
                  还没有账号。创建后，它用自己的账号拉代码、提合并请求
                </span>
                <Button size="small" type="primary" disabled={!i.healthy} onClick={() => onCreate(i.id, i.name)}>
                  创建账号
                </Button>
              </>
            ) : (
              <span className={styles.grow} style={{ color: "var(--fg-3)" }}>
                不能自动建账号：手工注册机器人账号后，在代码仓库里邀请
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ───────────────────────────────────────────── 共享


function SharedSection({ shared, filter }: { shared: SharedCredential[]; filter: CredentialKind | "all" }) {
  const shown = filter === "all" ? shared : shared.filter((c) => c.kind === filter);
  if (shown.length === 0) return null;
  return (
    <>
      <div className={styles.sectionHead}>
        <h3>共享凭据</h3>
        <span style={{ fontSize: 13, color: "var(--fg-3)" }}>管理员配置，所有智能体都能用；你有同名的会用你自己的</span>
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
          使用共享凭据
        </b>
        <Switch checked={on} loading={pending} onChange={onChange} />
      </div>
      <div style={{ marginTop: 4, fontSize: 13, color: "var(--fg-3)" }}>
        {on ? "管理员配的共享凭据也给这个数字员工用；同一个位置用它自己的" : "不使用管理员配的共享凭据，只用上面这些"}
      </div>
    </div>
  );
}

// ───────────────────────────────────────────── 弹窗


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
  const names = c.sites.map((s) => s.name).join("、");
  const regs = c.registrations.filter((r) => r.state === "registered");
  return (
    <Modal
      open
      title={`删除「${c.name}」？`}
      okText="删除"
      okButtonProps={{ danger: true }}
      cancelText="取消"
      confirmLoading={pending}
      onCancel={onClose}
      onOk={onOk}
    >
      {c.kind === "ssh" && (
        <>
          <p>智能体以后不能再用它访问 {names}。</p>
          {regs.length > 0 && <p>登记在 {regs.map((r) => `@${r.username}`).join("、")} 上的公钥一并删掉。</p>}
          <p style={{ color: "var(--fg-3)", fontSize: 13 }}>
            {c.source === "generate" ? "其他网站上的公钥，建议也去删掉。" : "你电脑上的密钥不受影响。"}
          </p>
        </>
      )}
      {(c.kind === "token" || c.kind === "password") && (
        <>
          <p>智能体以后访问 {names} 时不再带上它。</p>
          <p style={{ color: "var(--fg-3)", fontSize: 13 }}>要彻底作废，请到网站上吊销。</p>
        </>
      )}
      {(c.kind === "env" || c.kind === "file") && (
        <p>
          以后的命令里不再有 <span className={styles.code}>{c.kind === "env" ? `$${c.name}` : c.name}</span>。
        </p>
      )}
      {shared && <p style={{ color: "var(--fg-3)", fontSize: 13 }}>共享凭据：所有智能体都不再使用。</p>}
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
      title={`${site.name} 的身份变了`}
      okText="信任新身份"
      cancelText="先不处理"
      confirmLoading={pending}
      onCancel={onClose}
      onOk={onOk}
    >
      <p>
        智能体连接 <b>{site.ssh}</b> 时，发现它和上次记住的不一样，所以暂时停止使用这个网站。
      </p>
      <ul style={{ margin: "10px 0", paddingLeft: 20, color: "var(--fg-2)" }}>
        <li>这台服务器最近重装、迁移或升级过：点「信任新身份」</li>
        <li>不确定：先问一下它的管理员，再来确认</li>
      </ul>
      <details>
        <summary style={{ cursor: "pointer", color: "var(--fg-3)", fontSize: 13 }}>技术细节</summary>
        <div style={{ display: "grid", gridTemplateColumns: "60px 1fr", gap: "6px 10px", marginTop: 8, fontSize: 12 }}>
          <span style={{ color: "var(--fg-3)" }}>上次</span>
          <span className={styles.mono}>{site.fingerprints.join("\n") || "—"}</span>
          <span style={{ color: "var(--fg-3)" }}>这次</span>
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
      title={allDone ? "已生成并登记" : "把公钥加到网站上"}
      footer={
        <Button type="primary" onClick={onClose}>
          完成
        </Button>
      }
      onCancel={onClose}
    >
      {!allDone && <p style={{ marginBottom: 10 }}>还有网站要自己加公钥：</p>}
      <div className={styles.pubbox}>{c.public_key}</div>
      <div style={{ margin: "10px 0 16px" }}>
        <Button
          size="small"
          icon={<Icon name="copy" size={13} />}
          onClick={() =>
            void copyText(c.public_key ?? "").then((ok) => (ok ? message.success("已复制公钥") : message.error("复制失败，请手动复制")))
          }
        >
          复制公钥
        </Button>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {c.sites.map((s) => (
          <div key={siteKey(s)} style={{ display: "flex", alignItems: "center", gap: 10, border: "1px solid var(--line)", borderRadius: 10, padding: "9px 12px" }}>
            <b className={styles.grow}>{s.name}</b>
            {done(s) ? (
              <span className={styles.reg}>
                <Icon name="check" size={12} />
                已登记
              </span>
            ) : s.add_key_url ? (
              <a href={s.add_key_url} target="_blank" rel="noopener noreferrer">
                去添加 ↗
              </a>
            ) : (
              <span style={{ fontSize: 13, color: "var(--fg-3)" }}>到这个网站的个人设置里添加 SSH Key</span>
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
  const hint = useMemo(() => (name.trim() ? `@${name.trim()}` : "不填按代码仓库的规则生成（atlas- 开头）"), [name]);
  return (
    <Modal
      open
      title={`为 ${agentName} 创建 ${instanceName} 账号`}
      okText="创建"
      cancelText="取消"
      confirmLoading={pending}
      onCancel={onClose}
      onOk={() => onOk(name.trim())}
    >
      <div className={styles.field}>
        <span className={styles.label}>用户名</span>
        <Input style={{ width: 320 }} value={name} placeholder="例如 atlas-code-review" onChange={(e) => setName(e.target.value)} />
        <div className={styles.help}>{hint}</div>
      </div>
      <Typography.Paragraph type="secondary" style={{ fontSize: 13 }}>
        账号建成外部用户：只能看到被明确授权的项目。平台同时生成一把 SSH 密钥登记到这个账号，作为一条凭据放在这里。建好后去代码仓库把它加进项目。
      </Typography.Paragraph>
    </Modal>
  );
}
