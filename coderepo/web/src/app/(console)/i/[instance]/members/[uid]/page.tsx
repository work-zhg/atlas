"use client";

import { usePathParams } from "@atlas/site";
import { DataTable, ErrorBox, errorText, Icon, LoadMore, PageHead, PersonAvatar, RowActions, useDebounced } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Input, Modal, Result, Select, Tag } from "antd";
import { useEffect, useState } from "react";

import { Tip } from "@/components/common";
import { api } from "@/lib/api";
import { ACCOUNT_STATE, fmtTime } from "@/lib/format";
import { can, cannotReason, guard, useCurrentInstance } from "@/lib/session";
import type { Key } from "@/lib/types";
import { useUnmatched } from "@/lib/unmatched";

type Dialog = "create" | "link" | "invite" | "key" | null;

export default function MemberDetailView() {
  const { uid } = usePathParams("/i/[instance]/members/[uid]");
  const { instance } = useCurrentInstance();
  const iid = instance?.instance_uuid;
  const base = `/instances/${iid}/members/${uid}` as const;
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const [dialog, setDialog] = useState<Dialog>(null);
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [remoteId, setRemoteId] = useState<string | undefined>();

  const key = ["member", iid, uid];
  const { data, error, isFetching } = useQuery({
    queryKey: key,
    queryFn: () => api.get(base),
    enabled: !!iid && atLeast(instance?.level, "READ"),
  });
  const unreachable = !!data?.unreachable;
  useEffect(() => {
    if (unreachable) void qc.invalidateQueries({ queryKey: ["instances"] });
  }, [qc, unreachable]);
  const [typed, setTyped] = useState("");
  const { query: unmatched, users } = useUnmatched(iid, useDebounced(typed.trim(), 300), dialog === "link");
  const reload = async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: key }),
      qc.invalidateQueries({ queryKey: ["members", iid] }),
      qc.invalidateQueries({ queryKey: ["unmatched", iid] }),
    ]);
  };
  const done = (msg: string) => async () => {
    setDialog(null);
    setText("");
    setTitle("");
    setRemoteId(undefined);
    await reload();
    message.success(msg);
  };

  const create = useMutation({
    mutationFn: () => api.post(`${base}/account`, { username: text.trim() || null }),
    onSuccess: done("已创建账号"),
  });
  const link = useMutation({
    mutationFn: () => api.post(`${base}/account/link`, { remote_user_id: remoteId! }),
    onSuccess: done("已关联"),
  });
  const invite = useMutation({
    mutationFn: () => api.post(`${base}/account/invite`, { username: text.trim() }),
    onSuccess: done("已发出邀请"),
  });
  const unlink = useMutation({ mutationFn: () => api.del(`${base}/account`), onSuccess: done("已解除关联") });
  const block = useMutation({
    mutationFn: () => api.post(`${base}/account/block`),
    onSuccess: done("已在实例上停用"),
    onError: (e) => message.error(errorText(e)),
  });
  const addKey = useMutation({
    mutationFn: () => api.post(`${base}/keys`, { public_key: text, title: title.trim() || null }),
    onSuccess: done("已添加公钥"),
  });
  const removeKey = useMutation({
    mutationFn: (k: Key) => api.del(`${base}/keys/${k.id}`),
    onSuccess: done("已从实例删除"),
    onError: (e) => message.error(errorText(e)),
  });
  const offboard = useMutation({
    mutationFn: () => api.post(`/members/${uid}/offboard`),
    onSuccess: async (results) => {
      await reload();
      modal.info({
        title: "离职处理结果",
        width: 520,
        content: (
          <ul style={{ paddingLeft: 18, margin: 0 }}>
            {results.length === 0 && <li>他在任何实例上都没有关联的账号</li>}
            {results.map((r) => (
              <li key={r.instance_uuid}>
                {r.instance_name} @{r.username}：
                {r.outcome === "done" ? "已停用" : r.outcome === "skipped" ? `跳过（${r.reason}）` : `失败（${r.reason}）`}
              </li>
            ))}
          </ul>
        ),
      });
    },
    onError: (e) => message.error(errorText(e)),
  });

  if (!instance) return null;
  if (!atLeast(instance.level, "READ")) {
    return <Result status="403" title="看成员要这个实例的只读权限" />;
  }
  const write = guard(instance.level, "WRITE");
  const ok = instance.health === "ok" && !unreachable;
  const s = data?.subject;
  const acc = data?.account;
  const keysSupported = can(instance, "manage_keys");

  const accountActions = () => {
    if (!ok) return <span className="cr-xs" style={{ color: "var(--danger)" }}>实例连接失败，暂时不能操作</span>;
    if (!acc) {
      return (
        <div className="cr-row">
          {can(instance, "create_user") && (
            <Tip title={write.disabled ? write.title : !s?.active ? "已离职的人不能再建账号" : undefined}>
              <Button type="primary" size="small" icon={<Icon name="plus" size={14} />} disabled={write.disabled || !s?.active} onClick={() => setDialog("create")}>
                创建账号
              </Button>
            </Tip>
          )}
          {instance.kind === "github" ? (
            <Tip title={write.disabled ? write.title : undefined}>
              <Button size="small" icon={<Icon name="link" size={14} />} disabled={write.disabled} onClick={() => setDialog("invite")}>
                邀请
              </Button>
            </Tip>
          ) : (
            <Tip title={write.disabled ? write.title : undefined}>
              <Button size="small" icon={<Icon name="link" size={14} />} disabled={write.disabled} onClick={() => setDialog("link")}>
                关联已有
              </Button>
            </Tip>
          )}
        </div>
      );
    }
    return (
      <RowActions
        items={[
          {
            key: "unlink",
            icon: <Icon name="unlink" size={14} />,
            label: "解除关联（实例上的账号照常能用）",
            disabled: write.disabled,
            hint: write.title,
            onClick: () =>
              modal.confirm({
                title: `解除 @${acc.username} 和 ${s?.name} 的关联？`,
                content: "只删本系统里的对应关系，实例上的账号照常能用。",
                onOk: () => unlink.mutateAsync(),
              }),
          },
          {
            key: "block",
            icon: <Icon name="ban" size={14} />,
            label: "在实例上停用",
            danger: true,
            disabled: write.disabled || !can(instance, "block_user") || !!data?.remote?.blocked,
            hint: write.title ?? cannotReason(instance, "block_user"),
            onClick: () =>
              modal.confirm({
                title: `在 ${instance.name} 上停用 @${acc.username}？`,
                content: "停用后这个账号不能再登录、拉代码。",
                okText: "停用",
                okButtonProps: { danger: true },
                onOk: () => block.mutateAsync(),
              }),
          },
        ]}
      />    );
  };

  return (
    <>
      <PageHead
        back={`/i/${instance.instance_uuid}/members`}
        icon={s && <PersonAvatar name={s.name} digital={s.kind === "digital"} size={44} />}
        title={s?.name ?? "…"}
        tags={
          <>
            {s?.kind === "digital" && <Tag color="blue">数字员工</Tag>}
            {s && !s.active && <Tag color="error">已离职</Tag>}
          </>
        }
        sub={
          s &&
          (s.kind === "digital" ? `Atlas 智能体 · 所有者 ${s.owner_name ?? s.owner_uid ?? "—"}` : [s.email, s.dept].filter(Boolean).join(" · "))
        }
        extra={
          s &&
          !s.active && (
            <Button
              danger
              icon={<Icon name="ban" size={14} />}
              loading={offboard.isPending}
              onClick={() =>
                modal.confirm({
                  title: `为 ${s.name} 做离职处理？`,
                  content: "按对应关系找出这个人在每台实例上的账号逐个停用（只停你有读写权限的实例）",
                  okText: "停用这些账号",
                  okButtonProps: { danger: true },
                  onOk: () => offboard.mutateAsync(),
                })
              }
            >
              离职处理
            </Button>
          )
        }
      />
      <ErrorBox error={error} />
      {data?.error && <Alert type="warning" showIcon message={data.error} style={{ marginBottom: 16 }} />}
      <div className="cr-gap">
        <Card loading={isFetching && !data} styles={{ body: { padding: "14px 18px" } }}>
          <div className="cr-row">
            <span className="cr-sm cr-muted" style={{ width: 60 }}>
              账号
            </span>
            <div className="cr-grow">
              {acc ? (
                <span className="cr-row" style={{ flexWrap: "wrap" }}>
                  <b style={{ fontWeight: 600 }}>@{acc.username}</b>
                  <Tag color={ACCOUNT_STATE[acc.state].color} style={{ margin: 0 }}>
                    {ACCOUNT_STATE[acc.state].text}
                  </Tag>
                  {data?.remote?.external && (
                    <Tag style={{ margin: 0 }} title="只能看到被明确授权的项目">
                      外部用户
                    </Tag>
                  )}
                  {data?.remote?.blocked && <Tag style={{ margin: 0 }}>实例上已停用</Tag>}
                  {acc.created_by_platform && <span className="cr-xs cr-muted">由本系统创建</span>}
                </span>
              ) : (
                <>
                  <Tag style={{ margin: 0 }}>未关联</Tag>
                  {s?.kind === "digital" && !can(instance, "create_user") && (
                    <div className="cr-xs cr-muted" style={{ marginTop: 3 }}>
                      {instance.kind_title} 不能用接口建账号：先手工注册一个机器人账号，再邀请
                    </div>
                  )}
                </>
              )}
            </div>
            <div className="cr-nw">{accountActions()}</div>
          </div>
        </Card>
        {keysSupported && (
          <Card
            title={
              <div className="cr-card-h">
                <h2>SSH 公钥</h2>
                <span className="cr-sm cr-muted" style={{ fontWeight: 400 }}>
                  {data?.keys ? `${data.keys.length} · ` : ""}从 {instance.kind_title} 现取
                </span>
              </div>
            }
            extra={
              acc?.state === "linked" &&
              ok && (
                <Tip title={write.disabled ? write.title : undefined}>
                  <Button size="small" icon={<Icon name="plus" size={14} />} disabled={write.disabled} onClick={() => setDialog("key")}>
                    添加公钥
                  </Button>
                </Tip>
              )
            }
            styles={{ body: { padding: 0 } }}
          >
            <DataTable<Key>
              inset
              rowKey="id"
              dataSource={data?.keys ?? []}
              showHeader={false}
              empty={
                acc?.state !== "linked"
                  ? "先关联或创建账号"
                  : data?.keys
                    ? "还没有 SSH 公钥"
                    : (data?.error ?? "公钥没有取到，暂时不知道有没有")
              }
              columns={[
                {
                  render: (_, k) => (
                    <div className="cr-row">
                      <Icon name="key" style={{ color: "var(--fg-3)" }} />
                      <div>
                        <div className="cr-row" style={{ gap: 6 }}>
                          <b style={{ fontWeight: 550 }}>{k.title}</b>
                          {k.from_atlas && (
                            <Tag color="purple" style={{ margin: 0 }} title="标题以「Atlas · 」开头：是 Agent 平台为智能体登记的，删了对应的智能体会连不上">
                              来自 Atlas
                            </Tag>
                          )}
                        </div>
                        <div className="cr-xs cr-muted cr-mono">
                          {k.fingerprint ?? "—"} · {k.type ?? "?"}
                        </div>
                      </div>
                    </div>
                  ),
                },
                { width: 180, render: (_, k) => <span className="cr-sm cr-muted">添加于 {fmtTime(k.created_at)}</span> },
                {
                  width: 56,
                  align: "right",
                  render: (_, k) =>
                    ok && (
                      <RowActions
                        items={[
                          {
                            key: "remove",
                            label: "删除",
                            danger: true,
                            disabled: write.disabled,
                            hint: write.title,
                            onClick: () =>
                              modal.confirm({
                                title: `从这个实例删除公钥「${k.title}」？`,
                                content: k.from_atlas ? "它是 Agent 平台登记的：建议先到 Atlas 的凭据管理里删凭据。" : undefined,
                                okText: "删除",
                                okButtonProps: { danger: true },
                                onOk: () => removeKey.mutateAsync(k),
                              }),
                          },
                        ]}
                      />
                    ),
                },
              ]}
            />
          </Card>
        )}
      </div>
      <p className="cr-xs cr-muted" style={{ marginTop: 12 }}>
        他在哪些项目上有权限是跨项目的汇总，这一期不做；在项目页里能看到每个项目的成员。
      </p>

      <Modal
        open={dialog === "create"}
        title={`在 ${instance.name} 上为 ${s?.name ?? ""} 创建账号`}
        okText="创建"
        confirmLoading={create.isPending}
        onOk={() => create.mutate()}
        onCancel={() => setDialog(null)}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">
          {s?.kind === "digital"
            ? `数字员工建成外部用户（只能看到被授权的项目），用户名默认 ${instance.agent_prefix ?? "atlas-"} 前缀、邮箱 ${instance.agent_mail_domain ?? ""}，随机密码`
            : "用户名按实例规则（被占用时加数字后缀）、公司邮箱；建好后本人用「忘记密码」设一次密码"}
        </p>
        <Input placeholder="用户名（留空按规则生成）" value={text} onChange={(e) => setText(e.target.value)} />
        {create.error && <Alert type="error" showIcon message={errorText(create.error)} style={{ marginTop: 12 }} />}
      </Modal>

      <Modal
        open={dialog === "link"}
        title={`把 ${s?.name ?? ""} 关联到 ${instance.name} 上已有的账号`}
        okText="关联"
        okButtonProps={{ disabled: !remoteId }}
        confirmLoading={link.isPending}
        onOk={() => link.mutate()}
        onCancel={() => setDialog(null)}
        afterClose={() => setTyped("")}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">只列还没有对应关系的账号，从实例现取；没看到就输入用户名或邮箱搜</p>
        <Select
          showSearch
          style={{ width: "100%" }}
          loading={unmatched.isFetching}
          value={remoteId}
          onChange={setRemoteId}
          placeholder="选一个账号"
          filterOption={false}
          onSearch={setTyped}
          notFoundContent={unmatched.isFetching ? "正在取…" : unmatched.error ? errorText(unmatched.error) : "没有找到"}
          popupRender={(menu) => (
            <>
              {menu}
              <LoadMore query={unmatched} />
            </>
          )}
          options={users.map((u) => ({
            value: u.id,
            label: `@${u.username}${u.email ? ` · ${u.email}` : ""}${u.blocked ? "（已停用）" : ""}`,
          }))}
        />
        {link.error && <Alert type="error" showIcon message={errorText(link.error)} style={{ marginTop: 12 }} />}
      </Modal>

      <Modal
        open={dialog === "invite"}
        title={`邀请 ${s?.name ?? ""} 加入 ${instance.name}`}
        okText="发邀请"
        okButtonProps={{ disabled: !text.trim() }}
        confirmLoading={invite.isPending}
        onOk={() => invite.mutate()}
        onCancel={() => setDialog(null)}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">GitHub 不能用接口建账号：填对方已有的 GitHub 用户名，邀请进组织；对方接受后再看时自动变成已关联</p>
        <Input prefix="@" placeholder="GitHub 用户名" value={text} onChange={(e) => setText(e.target.value)} />
        {invite.error && <Alert type="error" showIcon message={errorText(invite.error)} style={{ marginTop: 12 }} />}
      </Modal>

      <Modal
        open={dialog === "key"}
        title={`给 @${acc?.username ?? ""} 添加 SSH 公钥`}
        okText="添加"
        okButtonProps={{ disabled: !text.trim() }}
        confirmLoading={addKey.isPending}
        onOk={() => addKey.mutate()}
        onCancel={() => setDialog(null)}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">贴 .pub 文件里的那一行（ssh-ed25519 AAAA… 开头）。私钥一律拒收；同一把公钥加两次只算一次</p>
        <Input.TextArea rows={4} className="cr-mono" value={text} onChange={(e) => setText(e.target.value)} placeholder="ssh-ed25519 AAAAC3Nza… zhou@MacBook-Pro" />
        <Input style={{ marginTop: 10 }} placeholder="标题（留空用公钥的备注）" value={title} onChange={(e) => setTitle(e.target.value)} />
        {addKey.error && <Alert type="error" showIcon message={errorText(addKey.error)} style={{ marginTop: 12 }} />}
      </Modal>
    </>
  );
}
