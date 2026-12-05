"use client";

/**
 * 一个项目（或群组）的成员（c4-model/coderepo/dynamic/dynamic-members.html、dynamic-grant.html）。
 *
 * 有效成员和角色由实例算好，这里标出来源：直接授权、继承自上级群组、共享自群组。只有直接授权能在这里改，
 * 继承和共享来的要到对应的群组上改。能管成员的：实例读写的人，或在项目上是维护者（管理员）以上的人，
 * 授出的角色不高于自己。对不上平台成员的账号单列。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Popconfirm, Select, Table, Tag } from "antd";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { AddMembersModal } from "@/components/AddMembersModal";
import { ErrorBox, Tip, Who } from "@/components/common";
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
  const { message } = App.useApp();
  const [adding, setAdding] = useState(false);
  const [linking, setLinking] = useState<MemberRow | null>(null);

  const key = ["project-members", iid, kind, id];
  const { data, error, isFetching } = useQuery({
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

  const removeCell = (m: MemberRow) =>
    canManage && m.direct_role ? (
      <Popconfirm
        title={`把 @${m.username} 从这里移除？`}
        description={m.source === "direct" ? undefined : "只移除直接授权；继承、共享来的权限还在"}
        onConfirm={() => remove.mutate(m)}
      >
        <Button size="small" type="text" icon={<Icon name="x" size={14} />} aria-label="移除" />
      </Popconfirm>
    ) : null;

  const p = data?.project;
  return (
    <>
      <div className="cr-page-head">
        <Link href={`/i/${instance.instance_uuid}/projects`}>
          <Button type="text" icon={<Icon name="left" />} aria-label="返回项目列表" />
        </Link>
        <div className="cr-grow">
          <h1 className="cr-row">
            <Icon name={kind === "groups" ? "folder" : "repo"} size={18} style={{ color: "var(--fg-3)" }} />
            {p?.path ?? "…"}
            {kind === "groups" && <Tag bordered={false}>群组</Tag>}
          </h1>
          {p?.description && <div className="sub">{p.description}</div>}
          {p && (p.ancestors.length > 0 || p.shares.length > 0) && (
            <div className="sub">
              {p.ancestors.length > 0 && <>上级群组 {p.ancestors.map((g) => g.path).join(" / ")}　</>}
              {p.shares.length > 0 && (
                <>共享给 {p.shares.map((s) => `${s.path}（最高${roleOf(roles, s.max_role)?.name ?? s.max_role}）`).join("、")}</>
              )}
            </div>
          )}
        </div>
        {p && (
          <a href={projectUrl(instance, p.path, p.web_url)} target="_blank" rel="noopener noreferrer">
            <Button icon={<Icon name="ext" size={14} />}>在 {instance.kind_title} 打开</Button>
          </a>
        )}
      </div>
      <ErrorBox error={error} />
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
        <Table<MemberRow>
          rowKey="remote_user_id"
          loading={isFetching}
          dataSource={data?.members ?? []}
          pagination={false}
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
            { width: 52, render: (_, m) => removeCell(m) },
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
          <Table<MemberRow>
            rowKey="remote_user_id"
            dataSource={data.unmatched}
            pagination={false}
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
                width: 200,
                align: "right",
                render: (_, m) => (
                  <div className="cr-row" style={{ justifyContent: "flex-end" }}>
                    <Tip title={write.disabled ? write.title : undefined}>
                      <Button size="small" type="text" disabled={write.disabled} onClick={() => setLinking(m)}>
                        关联到成员
                      </Button>
                    </Tip>
                    {canManage && m.direct_role && (
                      <Popconfirm title={`把 @${m.username} 从这里移除？`} onConfirm={() => remove.mutate(m)}>
                        <Button size="small" type="text" danger>
                          移除
                        </Button>
                      </Popconfirm>
                    )}
                  </div>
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
