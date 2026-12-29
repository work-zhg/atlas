"use client";

import { usePathParams } from "@atlas/site";
import { DataTable, date, errorText, Icon, LOCAL_PAGING, PageHead, type RowAction, RowActions } from "@atlas/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Select, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { AddMembersModal } from "@/components/AddMembersModal";
import { Who } from "@/components/common";
import { PickMemberModal } from "@/components/PickMemberModal";
import { api } from "@/lib/api";
import { projectUrl, roleOf, roleText, sourceText } from "@/lib/format";
import { can, guard, useCurrentInstance } from "@/lib/session";
import type { MemberRow } from "@/lib/types";

export default function ProjectMembersView() {
  const { id, ...at } = usePathParams("/i/[instance]/projects/[kind]/[id]");
  const kind = at.kind as "projects" | "groups";
  const { instance } = useCurrentInstance();
  const iid = instance?.instance_uuid;
  const base = `/instances/${iid}/${kind}/${id}/members` as const;
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const [adding, setAdding] = useState(false);
  const [linking, setLinking] = useState<MemberRow | null>(null);

  const key = ["project-members", iid, kind, id];
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: key,
    queryFn: () => api.get(base),
    enabled: !!iid,
  });
  const reload = () => qc.invalidateQueries({ queryKey: key });

  const change = useMutation({
    mutationFn: ({ m, role }: { m: MemberRow; role: string }) =>
      api.patch(`${base}/${m.remote_user_id}`, { role, expires_on: m.expires_on }),
    onSuccess: async () => {
      await reload();
      message.success(t("member.roleChanged"));
    },
    onError: (e) => message.error(errorText(e)),
  });
  const remove = useMutation({
    mutationFn: (m: MemberRow) => api.del(`${base}/${m.remote_user_id}`),
    onSuccess: async () => {
      await reload();
      message.success(t("common.removed"));
    },
    onError: (e) => message.error(errorText(e)),
  });
  const link = useMutation({
    mutationFn: ({ m, uid }: { m: MemberRow; uid: string }) =>
      api.post(`/instances/${iid}/unmatched/${m.remote_user_id}/link`, { subject_uid: uid }),
    onSuccess: async () => {
      setLinking(null);
      await reload();
      message.success(t("account.linked"));
    },
  });

  if (!instance) return null;
  const roles = data?.roles ?? instance.roles;
  const canManage = !!data?.can_manage;
  const grantable = roles.filter((r) => r.grantable && roles.indexOf(r) <= roles.findIndex((x) => x.key === data?.max_role));
  const write = guard(instance.level, "WRITE");
  const expire = can(instance, "expire");
  const manageRole = roleOf(roles, data?.manage_role ?? instance.manage_role);

  const roleCell = (m: MemberRow) =>
    canManage && m.source === "direct" && roles.findIndex((r) => r.key === m.role) <= roles.findIndex((r) => r.key === data?.max_role) ? (
      <Select
        size="small"
        value={m.role}
        style={{ minWidth: 150 }}
        loading={change.isPending && change.variables?.m.remote_user_id === m.remote_user_id}
        options={grantable.map((r) => ({ value: r.key, label: `${r.name} ${r.en}` }))}
        onChange={(role) => change.mutate({ m, role })}
      />
    ) : (
      <Tag style={{ margin: 0 }}>{roleText(roles, m.role)}</Tag>
    );

  const removal = (m: MemberRow): RowAction | false =>
    canManage &&
    !!m.direct_role && {
      key: "remove",
      label: t("common.remove"),
      danger: true,
      onClick: () =>
        modal.confirm({
          title: t("member.confirmRemove", { username: m.username }),
          content: m.source === "direct" ? undefined : t("member.removeEffect"),
          okText: t("common.remove"),
          okButtonProps: { danger: true },
          onOk: () => remove.mutateAsync(m),
        }),
    };

  const p = data?.project;
  return (
    <>
      <PageHead
        back={`/i/${instance.instance_uuid}/projects`}
        icon={<Icon name={kind === "groups" ? "folder" : "book"} size={20} style={{ color: "var(--fg-3)", marginTop: 4 }} />}
        title={p?.path ?? "…"}
        tags={kind === "groups" && <Tag bordered={false}>{t("project.group")}</Tag>}
        sub={
          p && (
            <>
              {p.description && <div>{p.description}</div>}
              {(p.ancestors.length > 0 || p.shares.length > 0) && (
                <div>
                  {p.ancestors.length > 0 && <>{t("project.parents", { names: p.ancestors.map((g) => g.path).join(" / ") })}　</>}
                  {p.shares.length > 0 && (
                    <>{t("project.sharedTo", { names: p.shares.map((s) => t("project.shareLine", { path: s.path, role: roleOf(roles, s.max_role)?.name ?? s.max_role })).join(t("common.listSeparator")) })}</>
                  )}
                </div>
              )}
            </>
          )
        }
        extra={
          p && (
            <Button icon={<Icon name="ext" size={14} />} href={projectUrl(instance, p.path, p.web_url)} target="_blank" rel="noopener noreferrer">
              {t("project.openIn", { kind: instance.kind_title })}
            </Button>
          )
        }
      />
      {data && !canManage && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 14 }}
          message={
            data.my_role
              ? t("project.viewOnly", { role: roleOf(roles, data.my_role)?.name ?? data.my_role, needed: manageRole?.name ?? "" })
              : instance.health !== "ok"
                ? t("project.unreachable")
                : t("project.instanceReadOnly")
          }
        />
      )}
      <Card
        title={
          <div className="cr-card-h">
            <h2>{t("common.members")}</h2>
            <span className="cr-muted cr-sm">{data ? data.members.length + data.unmatched.length : ""}</span>
          </div>
        }
        extra={
          canManage && (
            <Button type="primary" size="small" icon={<Icon name="plus" size={14} />} onClick={() => setAdding(true)}>
              {t("member.add")}
            </Button>
          )
        }
        styles={{ body: { padding: 0 } }}
      >
        <DataTable<MemberRow>
          inset
          rowKey="remote_user_id"
          loading={isFetching}
          error={error}
          onRetry={() => void refetch()}
          dataSource={data?.members ?? []}
          pagination={LOCAL_PAGING}
          empty={t("member.noneInProject")}
          columns={[
            { title: t("common.member"), render: (_, m) => (m.subject ? <Who s={m.subject} /> : null) },
            {
              title: t("common.account"),
              render: (_, m) => (
                <span className="cr-sm">
                  @{m.username}
                  {m.blocked && <Tag style={{ marginLeft: 6 }}>{t("common.disabled")}</Tag>}
                </span>
              ),
            },
            { title: t("common.role"), render: (_, m) => roleCell(m) },
            { title: t("common.source"), render: (_, m) => <span className="cr-sm cr-muted">{sourceText(m)}</span> },
            ...(expire
              ? [{ title: t("member.expires"), render: (_: unknown, m: MemberRow) => <span className="cr-sm">{m.expires_on ? date(m.expires_on) : <span className="cr-muted">{t("member.neverExpires")}</span>}</span> }]
              : []),
            { title: "", width: 56, align: "right" as const, render: (_: unknown, m: MemberRow) => <RowActions items={[removal(m)]} /> },
          ]}
        />
      </Card>
      {data && data.unmatched.length > 0 && (
        <Card
          style={{ marginTop: 16 }}
          title={
            <div className="cr-card-h">
              <Icon name="alert" style={{ color: "#b45309" }} />
              <h2>{t("member.unmatched")}</h2>
              <span className="cr-sm cr-muted" style={{ fontWeight: 400 }}>
                {t("member.unmatchedNote", { kind: instance.kind_title })}
              </span>
            </div>
          }
          styles={{ body: { padding: 0 } }}
        >
          <DataTable<MemberRow>
            inset
            rowKey="remote_user_id"
            dataSource={data.unmatched}
            pagination={LOCAL_PAGING}
            columns={[
              {
                title: t("common.account"),
                render: (_, m) => (
                  <span style={{ fontWeight: 550 }}>
                    @{m.username}
                    {m.blocked && <Tag style={{ marginLeft: 6 }}>{t("common.disabled")}</Tag>}
                  </span>
                ),
              },
              { title: t("common.role"), render: (_, m) => <Tag style={{ margin: 0 }}>{roleText(roles, m.role)}</Tag> },
              { title: t("common.source"), render: (_, m) => <span className="cr-sm cr-muted">{sourceText(m)}</span> },
              {
                title: "",
                align: "right",
                render: (_, m) => (
                  <RowActions
                    items={[
                      { key: "link", label: t("account.linkToMember"), primary: true, disabled: write.disabled, hint: write.title, onClick: () => setLinking(m) },
                      removal(m),
                    ]}
                  />
                ),
              },
            ]}
          />
        </Card>
      )}
      {data && (
        <AddMembersModal
          open={adding}
          instance={instance}
          kind={kind}
          id={id}
          roles={grantable}
          existing={new Set(data.members.map((m) => m.subject?.uid).filter((x): x is string => !!x))}
          onClose={() => setAdding(false)}
          onAdded={async () => {
            setAdding(false);
            await reload();
          }}
        />
      )}
      <PickMemberModal
        open={!!linking}
        title={linking ? t("account.linkToTitle", { username: linking.username }) : ""}
        hint={t("account.linkToNoteFull")}
        loading={link.isPending}
        error={link.error}
        onClose={() => setLinking(null)}
        onPick={(uid) => linking && link.mutate({ m: linking, uid })}
      />
    </>
  );
}
