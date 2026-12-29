"use client";

import { DataTable, ErrorBox, errorText, Icon, PAGE_SIZE, PageHead, PersonAvatar, Rich, RowActions, useDebounced, usePaging } from "@atlas/ui";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Dropdown, Empty, Form, Input, Modal, Select, Space, Switch, Tag, Tree, TreeSelect } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import { buildDeptTree, PersonCell, SquareIcon, StatusTag, UserSelect } from "@/components/common";
import { UserForm } from "@/components/UserForm";
import { api } from "@/lib/api";
import { useCan } from "@/lib/session";
import type { DeptDetail, DeptMember, DeptNode } from "@/lib/types";

export default function OrgPage() {
  const can = useCan();
  const router = useRouter();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const tree = useQuery({ queryKey: ["org", "tree"], queryFn: () => api.get("/depts/tree") });
  const [sel, setSel] = useState<string>();
  const [includeSub, setIncludeSub] = useState(true);
  const [q, setQ] = useState("");
  const rootId = tree.data?.find((d) => !d.parent_id)?.id;
  const current = sel ?? rootId;
  useEffect(() => {
    if (sel && tree.data && !tree.data.some((d) => d.id === sel)) setSel(undefined);
  }, [tree.data, sel]);

  const detail = useQuery({
    queryKey: ["org", "dept", current],
    queryFn: () => api.get(`/depts/${current}`),
    enabled: !!current,
  });
  const { page, pagination } = usePaging(`${current} ${includeSub}`);
  const members = useQuery({
    queryKey: ["org", "members", current, includeSub, page],
    queryFn: () => api.get(`/depts/${current}/members`, { include_sub: includeSub, page, size: PAGE_SIZE }),
    enabled: !!current,
    placeholderData: keepPreviousData,
  });

  const [form, setForm] = useState<null | "new" | "edit">(null);
  const [userForm, setUserForm] = useState(false);
  const [moveIn, setMoveIn] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["org"] });

  const { treeData, expanded } = useMemo(() => {
    const rows = tree.data ?? [];
    const kw = q.trim();
    let keep = rows;
    if (kw) {
      const byId = new Map(rows.map((d) => [d.id, d]));
      const ids = new Set<string>();
      for (const d of rows.filter((x) => x.name.includes(kw))) {
        for (let cur: DeptNode | undefined = d; cur; cur = cur.parent_id ? byId.get(cur.parent_id) : undefined) ids.add(cur.id);
      }
      keep = rows.filter((d) => ids.has(d.id));
    }
    return {
      treeData: buildDeptTree(keep, (d: DeptNode) => (
        <span className="uc-row" style={{ gap: 6 }}>
          <Icon name={d.parent_id ? "folder" : "building"} size={15} style={{ color: "var(--fg-4)" }} />
          <span className="uc-grow">{d.name}</span>
          <span className="uc-sub">{d.total_count}</span>
        </span>
      )),
      expanded: kw ? keep.map((d) => d.id) : undefined,
    };
  }, [tree.data, q]);

  const setLeader = useMutation({
    mutationFn: (uid: string | null) => api.patch(`/depts/${current}`, { leader_id: uid }),
    onSuccess: () => {
      refresh();
      message.success(t("org.leaderUpdated"));
    },
    onError: (e) => message.error(errorText(e)),
  });

  async function remove() {
    if (!detail.data) return;
    const gone = detail.data;
    try {
      const impact = await api.del(`/depts/${gone.id}`, { dry_run: true });
      modal.confirm({
        title: t("org.deleteTitle", { name: gone.name }),
        content: (
          <div>
            {t("org.confirmDelete", { path: gone.path.join(" / ") })}
            {(impact.grants > 0 || impact.data_acls > 0) && (
              <Alert style={{ marginTop: 8 }} type="warning" message={t("org.deleteEffect", { grants: impact.grants, dataAcls: impact.data_acls })} />
            )}
          </div>
        ),
        okText: t("common.delete"),
        okButtonProps: { danger: true },
        onOk: async () => {
          await api.del(`/depts/${gone.id}`);
          setSel(gone.parent_id ?? undefined);
          qc.removeQueries({ queryKey: ["org", "dept", gone.id] });
          qc.removeQueries({ queryKey: ["org", "members", gone.id] });
          await qc.invalidateQueries({ queryKey: ["org"], predicate: ({ queryKey }) => queryKey[2] !== gone.id });
          message.success(t("common.deleted"));
        },
      });
    } catch (e) {
      message.error(errorText(e));
    }
  }

  const d = detail.data;
  const failed = tree.error ?? detail.error;
  const deptName = new Map((tree.data ?? []).map((x) => [x.id, x.name]));
  return (
    <>
      <PageHead title={t("org.title")} sub={t("org.about")} />
      <div className="uc-split">
        <div className="uc-panel">
          <div className="uc-panel-head">
            <Input allowClear prefix={<Icon name="search" size={14} style={{ color: "var(--fg-4)" }} />} placeholder={t("org.search")} value={q} onChange={(e) => setQ(e.target.value)} />
            {can("org:manage") && d && <Button type="text" title={t("org.newUnder", { name: d.name })} icon={<Icon name="plus" />} onClick={() => setForm("new")} />}
          </div>
          <div className="uc-panel-body">
            {tree.isLoadingError ? (
              <ErrorBox error={tree.error} onRetry={() => void tree.refetch()} />
            ) : treeData.length > 0 ? (
              <Tree
                key={expanded ? "search" : "all"}
                blockNode
                treeData={treeData}
                defaultExpandAll
                {...(expanded ? { expandedKeys: expanded } : {})}
                selectedKeys={current ? [current] : []}
                onSelect={(keys) => keys[0] && setSel(String(keys[0]))}
              />
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={q ? t("org.noMatch") : undefined} />
            )}
          </div>
        </div>
        <Space direction="vertical" size={14} style={{ width: "100%", minWidth: 0 }}>
          <Card loading={!d && !failed}>
            {!d && <ErrorBox error={failed} onRetry={() => void refresh()} />}
            {d && (
              <>
                <div className="uc-sub">{d.path.join(" / ")}</div>
                <div className="uc-row" style={{ marginTop: 6, gap: 10, flexWrap: "wrap" }}>
                  <SquareIcon icon={d.parent_id ? "folder" : "building"} />
                  <h2 style={{ margin: 0, fontSize: 18 }}>{d.name}</h2>
                  {!d.parent_id && <Tag>{t("org.root")}</Tag>}
                  <div className="uc-grow" />
                  {can("grant:view") && (
                    <Button icon={<Icon name="shield" size={14} />} onClick={() => router.push(`/perm/grants?subject=dept:${d.id}`)}>
                      {t("grant.title")}
                    </Button>
                  )}
                  {can("org:manage") && (
                    <Button icon={<Icon name="plus" size={14} />} onClick={() => setForm("new")}>
                      {t("org.newChild")}
                    </Button>
                  )}
                  {can("org:manage") && (
                    <Button icon={<Icon name="pencil" size={14} />} onClick={() => setForm("edit")}>
                      {t("common.edit")}
                    </Button>
                  )}
                  {can("org:manage") && d.parent_id && (
                    <Dropdown trigger={["click"]} menu={{ items: [{ key: "del", danger: true, icon: <Icon name="trash" size={14} />, label: t("org.delete"), onClick: () => void remove() }] }}>
                      <Button type="text" aria-label={t("common.more")} icon={<Icon name="more" />} />
                    </Dropdown>
                  )}
                </div>
                <div className="uc-stats">
                  <div className="uc-stat">
                    <div className="k">{t("dept.leader")}</div>
                    <div className="v">
                      {d.leader ? (
                        <>
                          <PersonAvatar name={d.leader.name} size={22} />
                          {d.leader.name}
                          {d.leader.status === "disabled" && <Tag color="warning">{t("org.leaderDisabled")}</Tag>}
                        </>
                      ) : (
                        <span className="uc-muted" style={{ fontWeight: 500 }}>
                          {t("org.notSet")}
                        </span>
                      )}
                    </div>
                    {!d.leader && d.parent_id && <div className="uc-sub">{t("org.managerFromParent")}</div>}
                  </div>
                  <div className="uc-stat">
                    <div className="k">{t("common.members")}</div>
                    <div className="v">
                      <Rich>{t.rich("org.headcount", { count: d.direct_count, more: <span className="uc-sub" style={{ fontWeight: 500 }}>
                        {t("org.headcountBelow", { total: d.total_count })}
                      </span> })}</Rich>
                    </div>
                  </div>
                  <div className="uc-stat">
                    <div className="k">{t("org.children")}</div>
                    <div className="v">
                      {d.children.length ? (
                        d.children.map((c) => (
                          <Tag key={c.id} style={{ cursor: "pointer", marginInlineEnd: 0 }} onClick={() => setSel(c.id)}>
                            {c.name}
                          </Tag>
                        ))
                      ) : (
                        <span className="uc-muted" style={{ fontWeight: 500 }}>
                          {t("common.none")}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              </>
            )}
          </Card>
          <Card
            styles={{ body: { padding: 0 } }}
            title={
              <Space>
                <Rich>{t.rich("org.membersWithCount", { total: <span className="uc-sub">{t("org.people", { count: members.data?.total ?? 0 })}</span> })}</Rich>
                <span className="uc-row uc-sub" style={{ marginLeft: 8, fontWeight: 400 }}>
                  {t("org.includeChildren")} <Switch size="small" checked={includeSub} onChange={setIncludeSub} />
                </span>
              </Space>
            }
            extra={
              <Space>
                {can("org:manage") && (
                  <Button size="small" icon={<Icon name="login" size={14} />} onClick={() => setMoveIn(true)}>
                    {t("org.moveIn")}
                  </Button>
                )}
                {can("user:create") && (
                  <Button size="small" type="primary" icon={<Icon name="userPlus" size={14} />} onClick={() => setUserForm(true)}>
                    {t("user.new")}
                  </Button>
                )}
              </Space>
            }
          >
            <DataTable<DeptMember>
              inset
              rowKey="id"
              loading={members.isLoading}
              error={members.error ?? tree.error}
              onRetry={() => void refresh()}
              pagination={pagination(members.data?.total)}
              dataSource={members.data?.items ?? []}
              empty={t("org.noMembers")}
              onOpen={(u) => router.push(`/users/${u.id}`)}
              columns={[
                { title: t("common.member"), render: (_, u) => <PersonCell name={u.name} account={u.account} extra={u.is_leader && <Tag color="purple">{t("dept.leader")}</Tag>} /> },
                ...(includeSub ? [{ title: t("common.department"), render: (_: unknown, u: DeptMember) => deptName.get(u.dept_id ?? "") }] : []),
                { title: t("position.title"), render: (_, u) => u.positions?.join(t("common.listSeparator")) || <span className="uc-muted">—</span> },
                { title: t("common.status"), render: (_, u) => <StatusTag status={u.status} /> },
                {
                  title: "",
                  align: "right",
                  width: 56,
                  render: (_, u) =>
                    can("org:manage") &&
                    !u.is_leader &&
                    u.status !== "disabled" && (
                      <RowActions items={[{ key: "leader", icon: <Icon name="star" size={14} />, label: t("org.setLeader"), onClick: () => setLeader.mutate(u.id) }]} />
                    ),
                },
              ]}
            />
          </Card>
        </Space>
      </div>
      {d && form && <DeptForm mode={form} dept={d} tree={tree.data ?? []} onClose={() => setForm(null)} onCreated={setSel} />}
      <UserForm open={userForm} presetDept={current} onClose={() => setUserForm(false)} />
      {d && moveIn && <MoveInModal dept={d} onClose={() => setMoveIn(false)} />}
    </>
  );
}

class MoveCanceled extends Error {}

const LEADER_CANDIDATES = 50;

function DeptForm({
  mode,
  dept,
  tree,
  onClose,
  onCreated,
}: {
  mode: "new" | "edit";
  dept: DeptDetail;
  tree: DeptNode[];
  onClose: () => void;
  onCreated: (id: string) => void;
}) {
  const [form] = Form.useForm();
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const editing = mode === "edit";
  const [leaderQ, setLeaderQ] = useState("");
  const leaderKw = useDebounced(leaderQ.trim(), 300);
  const candidates = useQuery({
    queryKey: ["org", "members", dept.id, "leader", leaderKw],
    queryFn: () => api.get(`/depts/${dept.id}/members`, { include_sub: true, q: leaderKw, size: LEADER_CANDIDATES }),
    enabled: editing,
    placeholderData: keepPreviousData,
  });
  const leaderOptions = (candidates.data?.items ?? []).filter((u) => u.status !== "disabled").map((u) => ({ value: u.id, label: t("common.nameWithAccount", { name: u.name, account: u.account }) }));
  if (!leaderKw && dept.leader && !leaderOptions.some((o) => o.value === dept.leader!.id)) leaderOptions.unshift({ value: dept.leader.id, label: dept.leader.name });
  const exclude = useMemo(() => {
    const out = new Set<string>([dept.id]);
    let grew = true;
    while (grew) {
      grew = false;
      for (const d of tree) if (d.parent_id && out.has(d.parent_id) && !out.has(d.id)) out.add(d.id), (grew = true);
    }
    return out;
  }, [tree, dept.id]);

  async function submit(v: { name: string; parent_id?: string; leader_id?: string | null }) {
    try {
      if (!editing) {
        const r = await api.post("/depts", { parent_id: dept.id, name: v.name });
        await qc.invalidateQueries({ queryKey: ["org"] });
        message.success(t("org.created", { name: v.name }));
        onCreated(r.id);
        onClose();
        return;
      }
      await api.patch(`/depts/${dept.id}`, { name: v.name, leader_id: v.leader_id ?? null, version: dept.version });
      const target = v.parent_id;
      if (dept.parent_id && target && target !== dept.parent_id) {
        const pre = await api.post(`/depts/${dept.id}/move`, { parent_id: target }, { query: { dry_run: true } });
        await new Promise<void>((resolve, reject) =>
          modal.confirm({
            title: t("org.move"),
            content: (
              <div>
                {t("org.moveEffect", { depts: pre.dept_count, members: pre.member_count, path: pre.path_after })}
                {pre.leaders_to_clear.length > 0 && (
                  <Alert style={{ marginTop: 8 }} type="warning" message={t("org.clearsLeaders", { names: pre.leaders_to_clear.join(t("org.nameJoin")) })} />
                )}
                <div className="uc-muted" style={{ marginTop: 8 }}>
                  {t("org.moveRecalculates")}
                </div>
              </div>
            ),
            onOk: async () => {
              await api.post(`/depts/${dept.id}/move`, { parent_id: target });
              resolve();
            },
            onCancel: () => reject(new MoveCanceled()),
          }),
        );
      }
      qc.invalidateQueries({ queryKey: ["org"] });
      message.success(t("org.saved"));
      onClose();
    } catch (e) {
      if (e instanceof MoveCanceled) qc.invalidateQueries({ queryKey: ["org"] });
      else message.error(errorText(e));
    }
  }

  const parentTree = buildDeptTree(tree.filter((d) => !exclude.has(d.id)));
  return (
    <Modal open title={editing ? t("org.editTitle", { name: dept.name }) : t("org.newChildTitle", { name: dept.name })} onCancel={onClose} onOk={() => form.submit()} okText={t("common.save")} destroyOnHidden>
      <Form
        form={form}
        layout="vertical"
        onFinish={submit}
        initialValues={editing ? { name: dept.name, parent_id: dept.parent_id, leader_id: dept.leader?.id ?? null } : {}}
      >
        <Form.Item name="name" label={t("org.name")} rules={[{ required: true, message: t("org.enterName") }, { pattern: /^[^/]+$/, message: t("org.noSlash") }]}>
          <Input maxLength={50} />
        </Form.Item>
        {editing && dept.parent_id && (
          <Form.Item name="parent_id" label={t("org.parent")} extra={t("org.moveNote")}>
            <TreeSelect treeData={parentTree} treeDefaultExpandAll />
          </Form.Item>
        )}
        {editing ? (
          <Form.Item name="leader_id" label={t("dept.leader")} extra={t("org.leaderRule")}>
            <Select
              allowClear
              placeholder={t("org.leaderPlaceholder")}
              showSearch
              filterOption={false}
              onSearch={setLeaderQ}
              loading={candidates.isFetching}
              options={leaderOptions}
            />
          </Form.Item>
        ) : (
          <div className="uc-muted">{t("org.leaderLater")}</div>
        )}
      </Form>
    </Modal>
  );
}

function MoveInModal({ dept, onClose }: { dept: DeptDetail; onClose: () => void }) {
  const [ids, setIds] = useState<string[]>([]);
  const qc = useQueryClient();
  const { message } = App.useApp();
  async function ok() {
    if (!ids.length) return message.warning(t("org.chooseMembers"));
    try {
      const r = await api.post(`/depts/${dept.id}/members/move-in`, { user_ids: ids });
      qc.invalidateQueries({ queryKey: ["org"] });
      qc.invalidateQueries({ queryKey: ["users"] });
      if (r.leaders_to_clear.length) message.warning(t("org.movedInCleared", { moved: r.moved, names: r.leaders_to_clear.join(t("org.nameJoin")) }));
      else message.success(t("org.movedIn", { count: r.moved }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }
  return (
    <Modal open title={t("org.moveInTitle", { name: dept.name })} onCancel={onClose} onOk={ok} okText={t("org.moveInOk")}>
      <UserSelect multiple value={ids} onChange={(v) => setIds(v as string[])} />
      <div className="uc-muted" style={{ marginTop: 8 }}>
        {t("org.moveInNote", { name: dept.name })}
      </div>
    </Modal>
  );
}
