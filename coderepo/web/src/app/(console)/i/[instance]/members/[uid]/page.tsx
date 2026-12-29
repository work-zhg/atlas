"use client";

import { usePathParams } from "@atlas/site";
import { DataTable, dateTime, ErrorBox, errorText, Icon, LoadMore, PageHead, PersonAvatar, RowActions, useDebounced } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Input, Modal, Result, Select, Tag } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import { Tip } from "@/components/common";
import { api } from "@/lib/api";
import { ACCOUNT_STATE } from "@/lib/format";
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
    onSuccess: done(t("account.created")),
  });
  const link = useMutation({
    mutationFn: () => api.post(`${base}/account/link`, { remote_user_id: remoteId! }),
    onSuccess: done(t("account.linked")),
  });
  const invite = useMutation({
    mutationFn: () => api.post(`${base}/account/invite`, { username: text.trim() }),
    onSuccess: done(t("account.invited")),
  });
  const unlink = useMutation({ mutationFn: () => api.del(`${base}/account`), onSuccess: done(t("account.unlinked")) });
  const block = useMutation({
    mutationFn: () => api.post(`${base}/account/block`),
    onSuccess: done(t("account.disabledOn")),
    onError: (e) => message.error(errorText(e)),
  });
  const addKey = useMutation({
    mutationFn: () => api.post(`${base}/keys`, { public_key: text, title: title.trim() || null }),
    onSuccess: done(t("key.added")),
  });
  const removeKey = useMutation({
    mutationFn: (k: Key) => api.del(`${base}/keys/${k.id}`),
    onSuccess: done(t("key.removed")),
    onError: (e) => message.error(errorText(e)),
  });
  const offboard = useMutation({
    mutationFn: () => api.post(`/members/${uid}/offboard`),
    onSuccess: async (results) => {
      await reload();
      modal.info({
        title: t("leave.result"),
        width: 520,
        content: (
          <ul style={{ paddingLeft: 18, margin: 0 }}>
            {results.length === 0 && <li>{t("leave.noAccounts")}</li>}
            {results.map((r) => (
              <li key={r.instance_uuid}>
                {t("leave.resultLine", { instance: r.instance_name, username: r.username, result: r.outcome === "done" ? t("common.disabled") : r.outcome === "skipped" ? t("leave.skipped", { reason: r.reason }) : t("leave.failed", { reason: r.reason }) })}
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
    return <Result status="403" title={t("access.needRead")} />;
  }
  const write = guard(instance.level, "WRITE");
  const ok = instance.health === "ok" && !unreachable;
  const s = data?.subject;
  const acc = data?.account;
  const keysSupported = can(instance, "manage_keys");

  const accountActions = () => {
    if (!ok) return <span className="cr-xs" style={{ color: "var(--danger)" }}>{t("instance.unreachable")}</span>;
    if (!acc) {
      return (
        <div className="cr-row">
          {can(instance, "create_user") && (
            <Tip title={write.disabled ? write.title : !s?.active ? t("account.leftCantCreate") : undefined}>
              <Button type="primary" size="small" icon={<Icon name="plus" size={14} />} disabled={write.disabled || !s?.active} onClick={() => setDialog("create")}>
                {t("account.create")}
              </Button>
            </Tip>
          )}
          {instance.kind === "github" ? (
            <Tip title={write.disabled ? write.title : undefined}>
              <Button size="small" icon={<Icon name="link" size={14} />} disabled={write.disabled} onClick={() => setDialog("invite")}>
                {t("account.invite")}
              </Button>
            </Tip>
          ) : (
            <Tip title={write.disabled ? write.title : undefined}>
              <Button size="small" icon={<Icon name="link" size={14} />} disabled={write.disabled} onClick={() => setDialog("link")}>
                {t("account.linkExisting")}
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
            label: t("account.unlink"),
            disabled: write.disabled,
            hint: write.title,
            onClick: () =>
              modal.confirm({
                title: t("account.confirmUnlink", { username: acc.username, name: s?.name }),
                content: t("account.unlinkEffect"),
                onOk: () => unlink.mutateAsync(),
              }),
          },
          {
            key: "block",
            icon: <Icon name="ban" size={14} />,
            label: t("account.disableOn"),
            danger: true,
            disabled: write.disabled || !can(instance, "block_user") || !!data?.remote?.blocked,
            hint: write.title ?? cannotReason(instance, "block_user"),
            onClick: () =>
              modal.confirm({
                title: t("account.confirmDisable", { name: instance.name, username: acc.username }),
                content: t("account.disableEffect"),
                okText: t("common.disable"),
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
            {s?.kind === "digital" && <Tag color="blue">{t("common.digitalEmployee")}</Tag>}
            {s && !s.active && <Tag color="error">{t("member.left")}</Tag>}
          </>
        }
        sub={
          s &&
          (s.kind === "digital" ? t("member.agentOwner", { owner: s.owner_name ?? s.owner_uid ?? "—" }) : [s.email, s.dept].filter(Boolean).join(" · "))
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
                  title: t("leave.confirm", { name: s.name }),
                  content: t("leave.effect"),
                  okText: t("leave.ok"),
                  okButtonProps: { danger: true },
                  onOk: () => offboard.mutateAsync(),
                })
              }
            >
              {t("leave.title")}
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
              {t("common.account")}
            </span>
            <div className="cr-grow">
              {acc ? (
                <span className="cr-row" style={{ flexWrap: "wrap" }}>
                  <b style={{ fontWeight: 600 }}>@{acc.username}</b>
                  <Tag color={ACCOUNT_STATE[acc.state].color} style={{ margin: 0 }}>
                    {ACCOUNT_STATE[acc.state].text}
                  </Tag>
                  {data?.remote?.external && (
                    <Tag style={{ margin: 0 }} title={t("account.externalNote")}>
                      {t("account.external")}
                    </Tag>
                  )}
                  {data?.remote?.blocked && <Tag style={{ margin: 0 }}>{t("account.disabledMark")}</Tag>}
                  {acc.created_by_platform && <span className="cr-xs cr-muted">{t("account.bySystem")}</span>}
                </span>
              ) : (
                <>
                  <Tag style={{ margin: 0 }}>{t("account.notLinked")}</Tag>
                  {s?.kind === "digital" && !can(instance, "create_user") && (
                    <div className="cr-xs cr-muted" style={{ marginTop: 3 }}>
                      {t("account.cantCreateByApi", { kind: instance.kind_title })}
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
                <h2>{t("key.title")}</h2>
                <span className="cr-sm cr-muted" style={{ fontWeight: 400 }}>
                  {t("key.fromInstance", { total: data?.keys ? `${data.keys.length} · ` : "", kind: instance.kind_title })}
                </span>
              </div>
            }
            extra={
              acc?.state === "linked" &&
              ok && (
                <Tip title={write.disabled ? write.title : undefined}>
                  <Button size="small" icon={<Icon name="plus" size={14} />} disabled={write.disabled} onClick={() => setDialog("key")}>
                    {t("key.add")}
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
                  ? t("key.linkFirst")
                  : data?.keys
                    ? t("key.none")
                    : (data?.error ?? t("key.unknown"))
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
                            <Tag color="purple" style={{ margin: 0 }} title={t("key.atlasNote")}>
                              {t("key.fromAtlas")}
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
                { width: 180, render: (_, k) => <span className="cr-sm cr-muted">{t("key.addedAt", { time: dateTime(k.created_at) })}</span> },
                {
                  width: 56,
                  align: "right",
                  render: (_, k) =>
                    ok && (
                      <RowActions
                        items={[
                          {
                            key: "remove",
                            label: t("common.delete"),
                            danger: true,
                            disabled: write.disabled,
                            hint: write.title,
                            onClick: () =>
                              modal.confirm({
                                title: t("key.confirmDelete", { title: k.title }),
                                content: k.from_atlas ? t("key.atlasWarning") : undefined,
                                okText: t("common.delete"),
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
        {t("member.projectsNote")}
      </p>

      <Modal
        open={dialog === "create"}
        title={t("account.createTitle", { instance: instance.name, member: s?.name ?? "" })}
        okText={t("common.create")}
        confirmLoading={create.isPending}
        onOk={() => create.mutate()}
        onCancel={() => setDialog(null)}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">
          {s?.kind === "digital"
            ? t("account.digitalNote", { prefix: instance.agent_prefix ?? "atlas-", domain: instance.agent_mail_domain ?? "" })
            : t("account.userNote")}
        </p>
        <Input placeholder={t("account.usernameHint")} value={text} onChange={(e) => setText(e.target.value)} />
        {create.error && <Alert type="error" showIcon message={errorText(create.error)} style={{ marginTop: 12 }} />}
      </Modal>

      <Modal
        open={dialog === "link"}
        title={t("account.linkTitle", { member: s?.name ?? "", instance: instance.name })}
        okText={t("account.link")}
        okButtonProps={{ disabled: !remoteId }}
        confirmLoading={link.isPending}
        onOk={() => link.mutate()}
        onCancel={() => setDialog(null)}
        afterClose={() => setTyped("")}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">{t("account.linkNote")}</p>
        <Select
          showSearch
          style={{ width: "100%" }}
          loading={unmatched.isFetching}
          value={remoteId}
          onChange={setRemoteId}
          placeholder={t("account.choose")}
          filterOption={false}
          onSearch={setTyped}
          notFoundContent={unmatched.isFetching ? t("account.loading") : unmatched.error ? errorText(unmatched.error) : t("common.nothingFound")}
          popupRender={(menu) => (
            <>
              {menu}
              <LoadMore query={unmatched} />
            </>
          )}
          options={users.map((u) => ({
            value: u.id,
            label: `@${u.username}${u.email ? ` · ${u.email}` : ""}${u.blocked ? t("account.disabledSuffix") : ""}`,
          }))}
        />
        {link.error && <Alert type="error" showIcon message={errorText(link.error)} style={{ marginTop: 12 }} />}
      </Modal>

      <Modal
        open={dialog === "invite"}
        title={t("account.inviteTitle", { member: s?.name ?? "", instance: instance.name })}
        okText={t("account.sendInvite")}
        okButtonProps={{ disabled: !text.trim() }}
        confirmLoading={invite.isPending}
        onOk={() => invite.mutate()}
        onCancel={() => setDialog(null)}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">{t("account.githubNote")}</p>
        <Input prefix="@" placeholder={t("account.githubUsername")} value={text} onChange={(e) => setText(e.target.value)} />
        {invite.error && <Alert type="error" showIcon message={errorText(invite.error)} style={{ marginTop: 12 }} />}
      </Modal>

      <Modal
        open={dialog === "key"}
        title={t("key.addTitle", { username: acc?.username ?? "" })}
        okText={t("common.add")}
        okButtonProps={{ disabled: !text.trim() }}
        confirmLoading={addKey.isPending}
        onOk={() => addKey.mutate()}
        onCancel={() => setDialog(null)}
        destroyOnHidden
      >
        <p className="cr-sm cr-muted">{t("key.pasteNote")}</p>
        <Input.TextArea rows={4} className="cr-mono" value={text} onChange={(e) => setText(e.target.value)} placeholder="ssh-ed25519 AAAAC3Nza… zhou@MacBook-Pro" />
        <Input style={{ marginTop: 10 }} placeholder={t("key.titleHint")} value={title} onChange={(e) => setTitle(e.target.value)} />
        {addKey.error && <Alert type="error" showIcon message={errorText(addKey.error)} style={{ marginTop: 12 }} />}
      </Modal>
    </>
  );
}
