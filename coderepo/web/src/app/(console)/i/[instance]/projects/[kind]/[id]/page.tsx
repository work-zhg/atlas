"use client";

/**
 * 一个项目（或群组）的成员（c4-model/coderepo/dynamic/dynamic-members.html、dynamic-grant.html）。
 *
 * 有效成员和角色由实例算好，这里标出来源：直接授权、继承自上级群组、共享自群组。只有直接授权能在这里改，
 * 继承和共享来的要到对应的群组上改。能管成员的：实例读写的人，或在项目上是维护者（管理员）以上的人，
 * 授出的角色不高于自己。对不上平台成员的账号单列。
 */
import { DataTable, LOCAL_PAGING, PageHead, type RowAction, RowActions } from "@atlas/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Select, Tag } from "antd";
import { useParams } from "next/navigation";
import { useState } from "react";

import { AddMembersModal } from "@/components/AddMembersModal";
import { Who } from "@/components/common";
import { Icon } from "@/components/Icon";
import { PickMemberModal } from "@/components/PickMemberModal";
import { api } from "@/lib/api";
import { fmtDate, projectUrl, roleOf, roleText, sourceText } from "@/lib/format";
import { can, guard, useCurrentInstance } from "@/lib/session";
import type { MemberRow, MembersPage } from "@/lib/types";

export default function ProjectMembersView() {
  const { kind, id } = useParams<{ kind: "projects" | "groups"; id: string }>();
  const { instance } = useCurrentInstance();
  const iid = instance?.instance_uuid;
  const base = `/instances/${iid}/${kind}/${id}/members`;
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const [adding, setAdding] = useState(false);
  const [linking, setLinking] = useState<MemberRow | null>(null);

  const key = ["project-members", iid, kind, id];
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: key,
    queryFn: () => api.get<MembersPage>(base),
    enabled: !!iid,
  });
  const reload = () => qc.invalidateQueries({ queryKey: key });

  const change = useMutation({
    mutationFn: ({ m, role }: { m: MemberRow; role: string }) =>
      api.patch<void>(`${base}/${m.remote_user_id}`, { role, expires_on: m.expires_on }),
    onSuccess: async () => {
      await reload();
      message.success("已改角色");
    },
    onError: (e) => message.error((e as Error).message),
  });
  const remove = useMutation({
    mutationFn: (m: MemberRow) => api.delete<void>(`${base}/${m.remote_user_id}`),
    onSuccess: async () => {
      await reload();
      message.success("已移除");
    },
    onError: (e) => message.error((e as Error).message),
  });
  const link = useMutation({
    mutationFn: ({ m, uid }: { m: MemberRow; uid: string }) =>
      api.post<void>(`/instances/${iid}/unmatched/${m.remote_user_id}/link`, { subject_uid: uid }),
    onSuccess: async () => {
      setLinking(null);
      await reload();
      message.success("已关联");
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
      label: "移除",
      danger: true,
      onClick: () =>
        modal.confirm({
          title: `把 @${m.username} 从这里移除？`,
          content: m.source === "direct" ? undefined : "只移除直接授权；继承、共享来的权限还在。",
          okText: "移除",
          okButtonProps: { danger: true },
          onOk: () => remove.mutateAsync(m),
        }),
    };

  const p = data?.project;
  return (
    <>
      <PageHead
        back={`/i/${instance.instance_uuid}/projects`}
        icon={<Icon name={kind === "groups" ? "folder" : "repo"} size={20} style={{ color: "var(--fg-3)", marginTop: 4 }} />}
        title={p?.path ?? "…"}
        tags={kind === "groups" && <Tag bordered={false}>群组</Tag>}
        sub={
          p && (
            <>
              {p.description && <div>{p.description}</div>}
              {(p.ancestors.length > 0 || p.shares.length > 0) && (
                <div>
                  {p.ancestors.length > 0 && <>上级群组 {p.ancestors.map((g) => g.path).join(" / ")}　</>}
                  {p.shares.length > 0 && (
                    <>共享给 {p.shares.map((s) => `${s.path}（最高${roleOf(roles, s.max_role)?.name ?? s.max_role}）`).join("、")}</>
                  )}
                </div>
              )}
            </>
          )
        }
        extra={
          p && (
            <Button icon={<Icon name="ext" size={14} />} href={projectUrl(instance, p.path, p.web_url)} target="_blank" rel="noopener noreferrer">
              在 {instance.kind_title} 打开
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
              ? `你是这个项目的${roleOf(roles, data.my_role)?.name ?? data.my_role}，只能查看。管理成员需要${manageRole?.name ?? ""}以上的角色。`
              : instance.health !== "ok"
                ? "实例连接失败，暂时不能修改"
                : "你对这个实例只读，只能查看"
          }
        />
      )}
      <Card
        title={
          <div className="cr-card-h">
            <h2>成员</h2>
            <span className="cr-muted cr-sm">{data ? data.members.length + data.unmatched.length : ""}</span>
          </div>
        }
        extra={
          canManage && (
            <Button type="primary" size="small" icon={<Icon name="plus" size={14} />} onClick={() => setAdding(true)}>
              添加成员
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
          // 有效成员由实例合并继承、共享后一次给全，没有分页可用
          pagination={LOCAL_PAGING}
          empty="还没有成员"
          columns={[
            { title: "成员", render: (_, m) => (m.subject ? <Who s={m.subject} /> : null) },
            {
              title: "账号",
              render: (_, m) => (
                <span className="cr-sm">
                  @{m.username}
                  {m.blocked && <Tag style={{ marginLeft: 6 }}>已停用</Tag>}
                </span>
              ),
            },
            { title: "角色", render: (_, m) => roleCell(m) },
            { title: "来源", render: (_, m) => <span className="cr-sm cr-muted">{sourceText(m)}</span> },
            ...(expire
              ? [{ title: "到期", render: (_: unknown, m: MemberRow) => <span className="cr-sm">{m.expires_on ? fmtDate(m.expires_on) : <span className="cr-muted">不过期</span>}</span> }]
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
              <h2>对不上平台成员的账号</h2>
              <span className="cr-sm cr-muted" style={{ fontWeight: 400 }}>
                离职、外包或在 {instance.kind_title} 上手工加的，建议确认后移除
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
                title: "账号",
                render: (_, m) => (
                  <span style={{ fontWeight: 550 }}>
                    @{m.username}
                    {m.blocked && <Tag style={{ marginLeft: 6 }}>已停用</Tag>}
                  </span>
                ),
              },
              { title: "角色", render: (_, m) => <Tag style={{ margin: 0 }}>{roleText(roles, m.role)}</Tag> },
              { title: "来源", render: (_, m) => <span className="cr-sm cr-muted">{sourceText(m)}</span> },
              {
                title: "",
                align: "right",
                render: (_, m) => (
                  <RowActions
                    items={[
                      { key: "link", label: "关联到成员", primary: true, disabled: write.disabled, hint: write.title, onClick: () => setLinking(m) },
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
          base={base}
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
        title={linking ? `把 @${linking.username} 关联到平台成员` : ""}
        hint="写一条对应：这个实例账号就是他。他在这个实例上不能已经有别的账号"
        loading={link.isPending}
        error={link.error}
        onClose={() => setLinking(null)}
        onPick={(uid) => linking && link.mutate({ m: linking, uid })}
      />
    </>
  );
}
