"use client";

import { usePathParams } from "@atlas/site";
import { CardGrid, DataTable, ErrorBox, Icon, ItemCard, PAGE_SIZE, PageHead, PersonAvatar, usePaging } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Card, Descriptions, Dropdown, Empty, Pagination, Space, Tabs, Tag } from "antd";
import type { MenuProps } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
import { AppIcon, LevelTag, StatusTag } from "@/components/common";
import { UserForm } from "@/components/UserForm";
import { useUserActions } from "@/components/userActions";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { useCan, useMe } from "@/lib/session";
import type { Effective, LoginLog, MenuNode } from "@/lib/types";

function menuNames(nodes: MenuNode[]): string[] {
  return nodes.flatMap((n) => (n.children ? menuNames(n.children) : [n.name]));
}

export default function UserDetailPage() {
  const { id } = usePathParams("/[list]/[id]");
  const can = useCan();
  const { data: me } = useMe();
  const actions = useUserActions();
  const [edit, setEdit] = useState(false);
  const user = useQuery({ queryKey: ["user", id], queryFn: () => api.get(`/users/${id}`) });
  const digital = user.data?.user_type === "digital";
  const { page: logPage, pagination: logPaging } = usePaging(id);
  const logs = useQuery({
    queryKey: ["user", id, "logs", logPage],
    queryFn: () => api.get(`/users/${id}/login-logs`, { page: logPage, size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    enabled: user.data !== undefined && !digital,
  });
  const apps = useQuery({ queryKey: ["user", id, "apps"], queryFn: () => api.get(`/users/${id}/apps`) });
  const eff = useQuery({
    queryKey: ["user", id, "effective"],
    queryFn: () => api.get(`/users/${id}/effective`),
    enabled: can("grant:view"),
  });
  const u = user.data;
  if (!u) return user.error ? <ErrorBox error={user.error} onRetry={() => void user.refetch()} /> : <Card loading />;

  const more: MenuProps["items"] = [
    can("user:disable") && u.status === "locked" && { key: "unlock", icon: <Icon name="unlock" size={14} />, label: t("user.unlock"), onClick: () => void actions.unlock(u) },
    can("user:disable") &&
      (u.status === "disabled"
        ? { key: "enable", icon: <Icon name="check" size={14} />, label: t("common.enable"), onClick: () => void actions.enable(u) }
        : { key: "disable", icon: <Icon name="ban" size={14} />, label: u.id === me?.user.id ? t("user.cantDisableSelf") : t("common.disable"), danger: true, disabled: u.id === me?.user.id, onClick: () => actions.disable(u) }),
  ].filter(Boolean) as MenuProps["items"];

  const byApp = new Map<string, Effective["roles"]>();
  for (const r of eff.data?.roles ?? []) byApp.set(r.app, [...(byApp.get(r.app) ?? []), r]);
  const grants = eff.data ? [...eff.data.grants.own, ...eff.data.grants.inherited] : [];

  const info = digital ? (
    <Descriptions column={1} size="small" styles={{ label: { width: 110 } }}>
      <Descriptions.Item label={t("dept.leader")}>
        {u.owner ? (
          <Space>
            <PersonAvatar name={u.owner.name} size={22} />
            <Link href={`/users/${u.owner.id}`}>{u.owner.name}</Link>
            {u.owner.status === "disabled" && <Tag color="warning">{t("digital.transferOwner")}</Tag>}
          </Space>
        ) : (
          "—"
        )}
      </Descriptions.Item>
      <Descriptions.Item label={t("digital.sourceApp")}>{u.source_app?.name ?? "—"}</Descriptions.Item>
      <Descriptions.Item label={t("digital.externalRef")}>
        <span className="uc-mono uc-muted">{u.external_ref ?? "—"}</span>
      </Descriptions.Item>
      {u.description && <Descriptions.Item label={t("common.notes")}>{u.description}</Descriptions.Item>}
      <Descriptions.Item label={t("position.title")}>
        {u.positions?.join(t("common.listSeparator")) || "—"}
        {can("grant:view") && <Link href={`/perm/grants?subject=user:${u.id}`} style={{ marginLeft: 8 }}>{t("grant.go")}</Link>}
      </Descriptions.Item>
      {u.disabled_reason && <Descriptions.Item label={t("user.disabledReason")}>{u.disabled_reason}</Descriptions.Item>}
      <Descriptions.Item label={t("digital.canSignIn")}>
        <span className="uc-muted">{t("digital.cantSignIn")}</span>
      </Descriptions.Item>
      <Descriptions.Item label={t("common.createdAt")}>{fmtTime(u.created_at)}</Descriptions.Item>
    </Descriptions>
  ) : (
    <Descriptions column={1} size="small" styles={{ label: { width: 110 } }}>
      <Descriptions.Item label={t("common.email")}>{u.email}</Descriptions.Item>
      <Descriptions.Item label={t("user.phone")}>{u.phone || "—"}</Descriptions.Item>
      <Descriptions.Item label={t("common.department")}>{u.dept_path?.join(" / ")}</Descriptions.Item>
      <Descriptions.Item label={t("position.title")}>
        {u.positions?.join(t("common.listSeparator")) || "—"}
        {can("grant:view") && <Link href={`/perm/grants?subject=user:${u.id}`} style={{ marginLeft: 8 }}>{t("grant.go")}</Link>}
      </Descriptions.Item>
      <Descriptions.Item label={t("user.manager")}>
        {u.manager ? (
          <Space>
            <PersonAvatar name={u.manager.name} size={22} />
            <Link href={`/users/${u.manager.id}`}>{u.manager.name}</Link>
            <span className="uc-muted">{t("user.managerSource", { source: u.manager.source === "own_dept" ? t("user.fromOwnDept") : t("user.fromParentDept") })}</span>
          </Space>
        ) : (
          "—"
        )}
      </Descriptions.Item>
      {u.disabled_reason && <Descriptions.Item label={t("user.disabledReason")}>{u.disabled_reason}</Descriptions.Item>}
      <Descriptions.Item label={t("common.createdAt")}>{fmtTime(u.created_at)}</Descriptions.Item>
      <Descriptions.Item label={t("user.lastSignIn")}>{u.last_login_at ? fmtTime(u.last_login_at) : t("user.neverSignedIn")}</Descriptions.Item>
    </Descriptions>
  );

  const perm = eff.data ? (
    <Space direction="vertical" size={14} style={{ width: "100%" }}>
      <Card
        size="small"
        title={t("user.effectiveRoles")}
        extra={<Link href={`/perm/grants?subject=user:${u.id}`}>{t("user.goGrant")}</Link>}
        styles={{ body: { padding: 0 } }}
      >
        {byApp.size ? (
          <DataTable
            inset
            rowKey={(r) => `${r.app}:${r.id}`}
            dataSource={[...byApp.values()].flat()}
            columns={[
              {
                title: t("common.app"),
                width: 200,
                onCell: (r, i) => {
                  const rows = [...byApp.values()].flat();
                  const first = rows.findIndex((x) => x.app === r.app) === i;
                  return { rowSpan: first ? byApp.get(r.app)!.length : 0 };
                },
                render: (_, r) => <b>{r.app}</b>,
              },
              { title: t("common.role"), render: (_, r) => r.name },
              { title: t("common.source"), render: (_, r) => <span className="uc-muted">{r.sources.join(t("common.clauseSeparator"))}</span> },
            ]}
          />
        ) : (
          <Empty style={{ padding: 24 }} description={digital ? t("digital.noRolesAtAll") : t("user.noRolesAtAll")} />
        )}
      </Card>
      <div className="uc-two" style={{ alignItems: "start" }}>
        <Card size="small" title={t("user.effectiveGrants", { count: grants.length })}>
          {grants.length ? (
            grants.map((g) => (
              <div key={g.id} className="uc-row" style={{ justifyContent: "space-between", padding: "4px 0" }}>
                <span>
                  <Tag color={g.kind === "position" ? "blue" : "purple"}>{g.kind === "position" ? t("position.one") : t("common.role")}</Tag>
                  {g.target.name}
                </span>
                <span className="uc-muted">{g.subject.type === "user" ? t("grant.direct") : t("grant.deptSource", { name: g.subject.name, scope: g.include_sub ? t("grant.withChildren") : "" })}</span>
              </div>
            ))
          ) : (
            <span className="uc-muted">{t("user.noGrants")}</span>
          )}
        </Card>
        <UserDataCard id={u.id} />
      </div>
      <Card size="small" title={t("user.effectiveOps")}>
        {eff.data.apps.map((a) => (
          <div key={a.app.id} style={{ marginBottom: 14 }}>
            <div className="uc-row" style={{ fontWeight: 650 }}>
              <AppIcon app={a.app} size={22} />
              {a.app.name}
            </div>
            <div className="uc-sub" style={{ margin: "4px 0" }}>
              {t("user.menusAre", { menus: menuNames(a.menus).join(t("common.listSeparator")) || t("common.none") })}
            </div>
            <div>{a.permissions.length ? a.permissions.map((p) => <Tag key={p} className="uc-mono">{p}</Tag>) : <span className="uc-muted">{t("user.noOps")}</span>}</div>
          </div>
        ))}
      </Card>
    </Space>
  ) : (
    <Card loading />
  );

  return (
    <>
      <PageHead
        back={digital ? "/digital" : "/users"}
        icon={<PersonAvatar name={u.name} size={44} digital={digital} />}
        title={u.name}
        tags={
          <>
            <StatusTag status={u.status} />
            {digital && <Tag color="cyan">{t("common.digitalEmployee")}</Tag>}
            {u.must_change_password && <Tag color="gold">{t("user.mustChangePassword")}</Tag>}
            {u.uc_roles?.map((r) => (
              <Tag key={r} color="purple">
                {r}
              </Tag>
            ))}
          </>
        }
        sub={`${u.account} · ${digital ? t("user.sourceIs", { name: u.source_app?.name ?? "—" }) : u.dept_path?.join(" / ")}${u.positions?.length ? ` · ${u.positions.join(t("common.listSeparator"))}` : ""}`}
        extra={
          <>
            {can("user:edit") && !digital && (
              <Button icon={<Icon name="pencil" size={14} />} onClick={() => setEdit(true)}>
                {t("common.edit")}
              </Button>
            )}
            {can("user:reset_pwd") && !digital && u.status !== "disabled" && (
              <Button icon={<Icon name="key" size={14} />} onClick={() => actions.reset(u)}>
                {t("user.resetPassword")}
              </Button>
            )}
            {!!more?.length && (
              <Dropdown trigger={["click"]} menu={{ items: more }}>
                <Button type="text" aria-label={t("common.more")} icon={<Icon name="more" />} />
              </Dropdown>
            )}
          </>
        }
      />
      <Tabs
        items={[
          { key: "info", label: t("common.basicInfo"), children: <Card>{info}</Card> },
          ...(can("grant:view") ? [{ key: "perm", label: t("common.permissions"), children: perm }] : []),
          ...(digital
            ? []
            : [
                {
                  key: "logs",
                  label: t("user.signInLog"),
                  children: (
                    <DataTable<LoginLog>
                      rowKey={(r) => r.time}
                      loading={logs.isLoading}
                      error={logs.error}
                      onRetry={() => void logs.refetch()}
                      dataSource={logs.data?.items ?? []}
                      pagination={logPaging(logs.data?.total)}
                      empty={t("user.noSignIns")}
                      columns={[
                        { title: t("common.time"), render: (_, r) => fmtTime(r.time) },
                        { title: "IP", render: (_, r) => <span className="uc-mono">{r.ip ?? "—"}</span> },
                        { title: t("user.signInVia"), render: (_, r) => <span className="uc-muted">{r.app ?? t("user.unifiedSignIn")}</span> },
                        { title: t("common.result"), render: (_, r) => (r.ok ? <Tag color="success">{t("common.succeeded")}</Tag> : <Tag color="error">{t("user.signInFailed", { reason: r.reason })}</Tag>) },
                      ]}
                    />
                  ),
                },
              ]),
          {
            key: "apps",
            label: t("user.apps"),
            children: (apps.data ?? []).length ? (
              <CardGrid>
                {(apps.data ?? []).map((a) => (
                  <ItemCard
                    key={a.id}
                    icon={<AppIcon app={a} />}
                    title={a.name}
                    sub={a.description}
                  />
                ))}
              </CardGrid>
            ) : (
              <Empty description={t("user.noApps")} />
            ),
          },
        ]}
      />
      <UserForm open={edit} user={u} onClose={() => setEdit(false)} />
    </>
  );
}

function UserDataCard({ id }: { id: string }) {
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["user", id, "data", page],
    queryFn: () => api.get(`/users/${id}/data`, { page, size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  if (!q.data) return <Card size="small" title={t("data.permission")} loading={q.isLoading} />;
  const { total, items, types } = q.data;
  return (
    <Card size="small" title={t("data.permissionCount", { total: total + types.length })}>
      {[
        ...types.map((type) => ({ key: type.data_code, code: type.data_code, name: t("data.allOf", { name: type.name }), level: type.level })),
        ...items.map((d) => ({ key: d.id, code: d.data_code, name: d.data_name, level: d.level })),
      ].map((d) => (
        <div key={d.key} className="uc-row" style={{ justifyContent: "space-between", padding: "4px 0" }}>
          <span>
            <Tag className="uc-mono">{d.code}</Tag>
            {d.name}
          </span>
          <LevelTag level={d.level} />
        </div>
      ))}
      {!types.length && !items.length && <span className="uc-muted">{t("data.noPermission")}</span>}
      {total > PAGE_SIZE && (
        <Pagination size="small" style={{ marginTop: 10 }} current={page} pageSize={PAGE_SIZE} total={total} showSizeChanger={false} onChange={setPage} />
      )}
    </Card>
  );
}
