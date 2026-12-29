"use client";

import { DataTable, ErrorBox, errorText, Icon, PAGE_SIZE, RowActions, usePaging, Rich } from "@atlas/ui";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Empty, Form, Input, Modal, Select, Space, Tabs, Tag } from "antd";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import { AppIcon, PersonCell, StatusTag } from "@/components/common";
import { GrantToModal, useGrantMutations } from "@/components/grantActions";
import { api } from "@/lib/api";
import { useCan } from "@/lib/session";
import type { AppInfo, GrantRow, MenuItem, Operation, Role } from "@/lib/types";

export function menuRows(items: MenuItem[], parent: string | null = null, depth = 0): (MenuItem & { depth: number })[] {
  return items
    .filter((m) => m.parent_id === parent)
    .sort((a, b) => a.sort - b.sort)
    .flatMap((m) => [{ ...m, depth }, ...menuRows(items, m.id, depth + 1)]);
}

export function RoleForm({
  app,
  apps,
  mode,
  role,
  onClose,
  onDone,
}: {
  app?: AppInfo;
  apps?: AppInfo[];
  mode: "new" | "edit" | "copy";
  role: Role | null;
  onClose: () => void;
  onDone: (id: string, appId: string) => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm();
  async function submit(v: { name: string; code: string; description?: string; app_id?: string }) {
    const appId = app?.id ?? v.app_id!;
    try {
      if (mode === "edit" && role) {
        await api.patch(`/roles/${role.id}`, { name: v.name, description: v.description });
        onDone(role.id, appId);
      } else {
        const r = await api.post(`/apps/${appId}/roles`, { name: v.name, code: v.code, description: v.description, copy_from: mode === "copy" ? role?.id : undefined });
        onDone(r.id, appId);
      }
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }
  return (
    <Modal open title={mode === "edit" ? t("role.editTitle", { name: role?.name }) : mode === "copy" ? t("role.copyTitle", { name: role?.name }) : t("role.new")} onCancel={onClose} onOk={() => form.submit()} okText={t("common.save")}>
      <Form form={form} layout="vertical" onFinish={submit} initialValues={mode === "edit" ? role ?? {} : mode === "copy" ? { name: t("role.copyName", { name: role?.name }), description: role?.description } : {}}>
        {app ? (
          <div className="uc-muted" style={{ marginBottom: 12 }}>
            {t("role.appIs", { name: app.name })}
          </div>
        ) : (
          <Form.Item name="app_id" label={t("role.app")} extra={t("role.appNote")} rules={[{ required: true, message: t("role.enterApp") }]}>
            <Select options={(apps ?? []).map((a) => ({ value: a.id, label: a.name }))} placeholder={t("role.chooseApp")} />
          </Form.Item>
        )}
        <Form.Item name="name" label={t("role.name")} rules={[{ required: true }]}>
          <Input maxLength={32} />
        </Form.Item>
        <Form.Item name="code" label={t("role.code")} extra={t("role.codeNote")} rules={mode === "edit" ? [] : [{ required: true, pattern: /^[A-Z][A-Z0-9_]{1,31}$/, message: t("position.codeRule") }]}>
          <Input disabled={mode === "edit"} />
        </Form.Item>
        <Form.Item name="description" label={t("common.notes")}>
          <Input maxLength={200} />
        </Form.Item>
        {mode === "copy" && <Alert type="info" showIcon message={t("role.copyNote")} />}
      </Form>
    </Modal>
  );
}

export function RoleDetail({ app, roleId, onEdit, onDeleted }: { app: AppInfo; roleId: string; onEdit: (mode: "edit" | "copy") => void; onDeleted: () => void }) {
  const can = useCan();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const role = useQuery({ queryKey: ["role", roleId], queryFn: () => api.get(`/roles/${roleId}`) });
  const ops = useQuery({ queryKey: ["app", app.id, "ops"], queryFn: () => api.get(`/apps/${app.id}/operations`) });
  const menus = useQuery({ queryKey: ["app", app.id, "menus"], queryFn: () => api.get(`/apps/${app.id}/menus`) });
  const grants = useQuery({ queryKey: ["role", roleId, "grants"], queryFn: () => api.get(`/roles/${roleId}/grants`) });
  const { page, pagination } = usePaging(roleId);
  const holders = useQuery({
    queryKey: ["role", roleId, "holders", page],
    queryFn: () => api.get(`/roles/${roleId}/holders`, { page, size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const grantActs = useGrantMutations();
  const [opIds, setOpIds] = useState<string[]>([]);
  const [menuIds, setMenuIds] = useState<string[]>([]);
  const [grantTo, setGrantTo] = useState(false);
  const r = role.data;
  useEffect(() => {
    if (r) {
      setOpIds(r.operation_ids ?? []);
      setMenuIds(r.menu_ids ?? []);
    }
  }, [r]);
  const editable = !!r && can("role:manage") && !r.is_builtin && !r.shared;
  const modules = useMemo(() => {
    const m = new Map<string, Operation[]>();
    for (const o of ops.data ?? []) m.set(o.module, [...(m.get(o.module) ?? []), o]);
    return [...m.entries()];
  }, [ops.data]);
  const refreshLists = () => (qc.invalidateQueries({ queryKey: ["app", app.id] }), qc.invalidateQueries({ queryKey: ["roles"] }));
  const save = useMutation({
    mutationFn: (kind: "operations" | "menus") => api.put(`/roles/${roleId}/${kind}`, { ids: kind === "operations" ? opIds : menuIds }),
    onSuccess: () => (qc.invalidateQueries({ queryKey: ["role", roleId] }), refreshLists(), message.success(t("role.savedNote"))),
    onError: (e) => message.error(errorText(e)),
  });
  if (!r) return role.error ? <ErrorBox error={role.error} onRetry={() => void role.refetch()} /> : <Card loading />;

  async function remove() {
    const pre = await api.del(`/roles/${roleId}`, { dry_run: true });
    modal.confirm({
      title: t("role.deleteTitle", { name: r!.name }),
      content: t("role.deleteEffect", { grants: pre.grants, more: pre.positions.length ? t("role.deleteFromPositions", { positions: pre.positions.join(t("common.listSeparator")) }) : "", holders: pre.holders }),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => (await api.del(`/roles/${roleId}`), refreshLists(), onDeleted(), message.success(t("common.deleted"))),
    });
  }

  const menuList = menuRows(menus.data ?? []);
  const descendants = (id: string): string[] => (menus.data ?? []).filter((m) => m.parent_id === id).flatMap((m) => [m.id, ...descendants(m.id)]);
  const saveBar = (kind: "operations" | "menus") =>
    editable ? (
      <div className="uc-row" style={{ marginTop: 12 }}>
        <span className="uc-sub">{t("role.saveEffect", { total: holders.data?.total ?? 0 })}</span>
        <div className="uc-grow" />
        <Button type="primary" onClick={() => save.mutate(kind)} loading={save.isPending}>
          {t("common.save")}
        </Button>
      </div>
    ) : (
      <div className="uc-sub" style={{ marginTop: 12 }}>
        {r.is_builtin
          ? t("role.builtInFixed")
          : r.shared
            ? t("role.builtInShared")
            : t("role.viewOnly")}
      </div>
    );

  return (
    <Card>
      <div className="uc-row" style={{ alignItems: "flex-start", gap: 10 }}>
        <div className="uc-grow">
          <div className="uc-row" style={{ flexWrap: "wrap" }}>
            <span style={{ fontSize: 18, fontWeight: 650 }}>{r.name}</span>
            <span className="uc-mono uc-muted">{r.code}</span>
            {(r.is_builtin || r.shared) && <Tag>{t("common.builtIn")}</Tag>}
          </div>
          <div className="uc-row uc-sub" style={{ marginTop: 4 }}>
            <AppIcon app={app} size={18} />
            {app.name}
            {r.description && <span>· {r.description}</span>}
          </div>
        </div>
        <RowActions
          items={[
            editable && { key: "edit", label: t("common.edit"), primary: true, onClick: () => onEdit("edit") },
            can("role:manage") && { key: "copy", label: t("common.copy"), primary: true, onClick: () => onEdit("copy") },
            editable && { key: "del", label: t("common.delete"), danger: true, onClick: () => void remove() },
          ]}
        />
      </div>
      <Tabs
        style={{ marginTop: 8 }}
        items={[
          {
            key: "ops",
            label: t("role.ops", { count: opIds.length }),
            children: (
              <>
                {modules.map(([mod, list]) => (
                  <div key={mod} style={{ border: "1px solid var(--line)", borderRadius: 10, marginBottom: 10, overflow: "hidden" }}>
                    <div style={{ padding: "8px 12px", background: "var(--bg-side)", borderBottom: "1px solid var(--line)" }}>
                      <Checkbox
                        disabled={!editable}
                        checked={list.every((o) => opIds.includes(o.id))}
                        indeterminate={list.some((o) => opIds.includes(o.id)) && !list.every((o) => opIds.includes(o.id))}
                        onChange={(e) => setOpIds(e.target.checked ? [...new Set([...opIds, ...list.map((o) => o.id)])] : opIds.filter((x) => !list.some((o) => o.id === x)))}
                      >
                        <b>{mod}</b> <span className="uc-sub">{list.filter((o) => opIds.includes(o.id)).length}/{list.length}</span>
                      </Checkbox>
                    </div>
                    <div className="uc-two" style={{ gap: "6px 12px", padding: "10px 12px" }}>
                      {list.map((o) => (
                        <Checkbox key={o.id} disabled={!editable} checked={opIds.includes(o.id)} onChange={(e) => setOpIds(e.target.checked ? [...opIds, o.id] : opIds.filter((x) => x !== o.id))}>
                          {o.name} <span className="uc-mono uc-muted">{o.code}</span>
                        </Checkbox>
                      ))}
                    </div>
                  </div>
                ))}
                {!modules.length && <Empty description={t("role.noOps")} />}
                {saveBar("operations")}
              </>
            ),
          },
          {
            key: "menus",
            label: t("role.menus", { count: menuIds.length }),
            children: (
              <>
                {menuList.map((m) => {
                  const kids = descendants(m.id).filter((id) => (menus.data ?? []).find((x) => x.id === id)?.type === "menu");
                  const checked = m.is_public || menuIds.includes(m.id) || (m.type === "dir" && kids.some((k) => menuIds.includes(k) || (menus.data ?? []).find((x) => x.id === k)?.is_public));
                  return (
                    <div key={m.id} style={{ paddingLeft: m.depth * 22, padding: "3px 0 3px " + m.depth * 22 + "px" }}>
                      <Checkbox
                        disabled={!editable || m.is_public}
                        checked={checked}
                        onChange={(e) => {
                          const ids = m.type === "dir" ? kids : [m.id];
                          setMenuIds(e.target.checked ? [...new Set([...menuIds, ...ids])] : menuIds.filter((x) => !ids.includes(x)));
                        }}
                      >
                        {m.type === "dir" ? <b>{m.name}</b> : m.name} {m.path && <span className="uc-mono uc-muted">{m.path}</span>} {m.type === "dir" && <Tag>{t("common.directory")}</Tag>}
                        {m.is_public && <Tag color="green">{t("role.public")}</Tag>}
                      </Checkbox>
                    </div>
                  );
                })}
                {!menuList.length && <Empty description={t("role.noMenus")} />}
                <div className="uc-sub" style={{ marginTop: 8 }}>
                  {t("role.menusNote")}
                </div>
                {saveBar("menus")}
              </>
            ),
          },
          {
            key: "grants",
            label: t("role.grants", { count: grants.data?.grants.length ?? 0 }),
            children: (
              <Space direction="vertical" size={14} style={{ width: "100%" }}>
                <Card
                  size="small"
                  title={t("role.directTargets")}
                  styles={{ body: { padding: 0 } }}
                  extra={
                    can("grant:manage") && (
                      <Button size="small" type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setGrantTo(true)}>
                        {t("grant.action")}
                      </Button>
                    )
                  }
                >
                  <DataTable<GrantRow>
                    inset
                    rowKey="id"
                    dataSource={grants.data?.grants ?? []}
                    empty={t("role.noDirect")}
                    columns={[
                      { title: t("data.target"), render: (_, g) => <span className="uc-row"><Icon name={g.subject.type === "user" ? "user" : "building"} size={14} />{g.subject.name}</span> },
                      { title: t("common.scope"), render: (_, g) => (g.subject.type === "user" ? t("role.self") : g.include_sub ? t("role.deptAndBelow") : t("data.onlyThis")) },
                      { title: t("role.covers"), dataIndex: "covered" },
                      { title: "", align: "right", width: 56, render: (_, g) => can("grant:manage") && <RowActions items={[{ key: "revoke", label: t("common.revoke"), danger: true, onClick: () => grantActs.revoke(g) }]} /> },
                    ]}
                  />
                </Card>
                <Card size="small" title={t("role.viaPosition")} extra={<span className="uc-sub">{t("role.viaPositionNote", { name: r.name })}</span>}>
                  {grants.data?.positions.length ? (
                    grants.data.positions.map((p) => (
                      <div key={p.id} style={{ padding: "4px 0" }}>
                        <Rich>{t.rich("role.positionLine", { name: <b>{p.name}</b> })}</Rich>{p.grants.map((g) => <Tag key={g.id}>{g.subject.name}</Tag>)}
                        {!p.grants.length && <span className="uc-muted">{t("role.notGranted")}</span>}
                      </div>
                    ))
                  ) : (
                    <span className="uc-muted">{t("role.noPosition")}</span>
                  )}
                </Card>
              </Space>
            ),
          },
          {
            key: "holders",
            label: t("role.holders", { total: holders.data?.total ?? 0 }),
            children: (
              <DataTable
                inset
                rowKey={(h) => h.user.id}
                loading={holders.isLoading}
                error={holders.error}
                onRetry={() => void holders.refetch()}
                dataSource={holders.data?.items ?? []}
                empty={t("role.noHolders")}
                pagination={pagination(holders.data?.total)}
                columns={[
                  { title: t("role.holder"), render: (_, h) => <PersonCell name={h.user.name} account={h.user.account} extra={h.user.status === "disabled" && <StatusTag status="disabled" />} /> },
                  { title: t("common.department"), dataIndex: "dept" },
                  { title: t("common.source"), render: (_, h) => <span className="uc-muted">{h.sources.join(t("common.listSeparator"))}</span> },
                ]}
              />
            ),
          },
        ]}
      />
      {grantTo && <GrantToModal kind="role" target={r} onClose={() => setGrantTo(false)} />}
    </Card>
  );
}
