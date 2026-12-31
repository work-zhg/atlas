"use client";

import { DataTable, errorText, Icon, PAGE_SIZE, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Drawer, Modal, Radio, Select, Space, Tag } from "antd";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { LevelTag, PersonCell, SquareIcon, SubjectPicker, toSubjects, type SubjectValue } from "@/components/common";
import { api } from "@/lib/api";
import { fmtTime, LEVEL } from "@/lib/format";
import type { DataHolder, DataRow, DataTypeInfo, Granted, GrantLevel, GrantSource, NewAcl, TypeAcl } from "@/lib/types";

const srcText = (s: GrantSource) =>
  t("data.sourceLevel", {
    source: `${s.scope === "data_type" ? t("data.wholeType") : ""}${s.type === "USER" ? t("grant.direct") : t("data.deptSource", { dept: s.dept, scope: s.include_sub ? t("grant.withChildren") : "" })}`,
    level: LEVEL[s.level].label,
  });
const LEVEL_OPTS = (["READ", "WRITE", "OWNER"] as const).map((l) => ({ value: l, label: LEVEL[l].label }));

export function DataList({ all }: { all: boolean }) {
  const asked = useSearchParams();
  const [code, setCode] = useState(asked.get("type") ?? undefined);
  const [typed, setTyped] = useState(asked.get("q") ?? "");
  const q = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${code} ${q}`);
  const [open, setOpen] = useState<string>();
  const types = useQuery({ queryKey: ["data-types"], queryFn: () => api.get("/data-types") });
  const list = useQuery({
    queryKey: ["data", all, code, q, page],
    queryFn: () => api.get("/data", { scope: all ? "all" : "mine", data_code: code, q, page, size: PAGE_SIZE }),
  });
  return (
    <>
      <Card
        title={t("data.items")}
        extra={
          <Space wrap>
            <Select
              allowClear
              placeholder={t("data.allTypes")}
              style={{ width: 200 }}
              value={code}
              onChange={(v) => setCode(v)}
              options={(types.data ?? []).map((t) => ({ value: t.code, label: t.name }))}
            />
            <SearchInput placeholder={t("data.search")} width={220} value={typed} onChange={setTyped} />
          </Space>
        }
        styles={{ body: { padding: 0 } }}
      >
        <DataTable<DataRow>
          inset
          rowKey="id"
          loading={list.isLoading}
          error={list.error}
          onRetry={() => void list.refetch()}
          dataSource={list.data?.items ?? []}
          empty={q || code ? t("data.noMatch") : t("data.none")}
          onOpen={(r) => setOpen(r.id)}
          pagination={pagination(list.data?.total)}
          columns={[
            {
              title: t("data.title"),
              render: (_, r) => (
                <>
                  <b>{r.data_name ?? r.data_id}</b>
                  <div className="uc-sub uc-mono">{r.data_id}</div>
                </>
              ),
            },
            {
              title: t("common.type"),
              render: (_, r) => (
                <span className="uc-row">
                  {r.data_type_name}
                  <span className="uc-muted uc-nw">{r.app}</span>
                </span>
              ),
            },
            { title: "Owner", render: (_, r) => (r.owners.length ? r.owners.join(t("common.listSeparator")) : <span style={{ color: "var(--danger)" }}>{t("data.noOwner")}</span>) },
            { title: t("grant.title"), render: (_, r) => <span className="uc-muted uc-nw">{t("data.grantCount", { users: r.user_grants, depts: r.dept_grants })}</span> },
            { title: t("common.create"), render: (_, r) => <span className="uc-muted uc-nw">{fmtTime(r.created_at)}</span> },
          ]}
        />
      </Card>
      <Drawer open={!!open} width={640} onClose={() => setOpen(undefined)} destroyOnHidden title={null} closable={false} styles={{ body: { padding: 0 } }}>
        {open && <DataDetailView id={open} onClose={() => setOpen(undefined)} />}
      </Drawer>
    </>
  );
}

function DataDetailView({ id, onClose }: { id: string; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [adding, setAdding] = useState(false);
  const q = useQuery({ queryKey: ["data", "detail", id], queryFn: () => api.get(`/data/${id}`) });
  const { page, pagination } = usePaging(id);
  const holders = useQuery({
    queryKey: ["data", "holders", id, page],
    queryFn: () => api.get(`/data/${id}/holders`, { page, size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const d = q.data;
  const refresh = () => qc.invalidateQueries({ queryKey: ["data"] });

  async function act(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      refresh();
      message.success(ok);
    } catch (e) {
      message.error(errorText(e));
      refresh();
    }
  }

  if (!d) return <Card loading={q.isLoading}>{q.error ? errorText(q.error) : null}</Card>;
  return (
    <>
      <div className="uc-row" style={{ gap: 10, padding: "16px 20px", borderBottom: "1px solid var(--line)" }}>
        <SquareIcon icon="database" size={36} />
        <div className="uc-grow">
          <h2 style={{ margin: 0, fontSize: 17 }}>{d.data_name ?? d.data_id}</h2>
          <div className="uc-sub">
            <span className="uc-mono">{d.data_code}</span> · {d.data_type_name} · {d.app} · <span className="uc-mono">{d.data_id}</span>
          </div>
        </div>
        <Button type="text" aria-label={t("common.close")} icon={<Icon name="x" />} onClick={onClose} />
      </div>
      <div style={{ padding: "16px 20px" }}>
        <div className="uc-row" style={{ marginBottom: 12 }}>
          <span className="uc-muted">{t("data.myAccess")}</span>
          <LevelTag level={d.my_level} />
          {d.my_sources.length > 0 && <span className="uc-sub">{t("data.from", { sources: d.my_sources.map(srcText).join(t("common.listSeparator")) })}</span>}
        </div>
        {!d.can_manage && <Alert style={{ marginBottom: 12 }} type="info" showIcon message={t("data.ownerOnly")} />}
        {d.can_manage && !d.is_owner && <Alert style={{ marginBottom: 12 }} type="info" showIcon message={t("data.asTypeOwner", { name: d.data_type_name })} />}
        {!d.has_active_owner && <Alert style={{ marginBottom: 12 }} type="warning" showIcon message={t("data.ownerGone")} />}

        <div className="uc-row" style={{ margin: "4px 0 8px" }}>
          <b>{t("grant.title")}</b>
          <span className="uc-sub">{t("data.itemCount", { count: d.acl.length })}</span>
          <div className="uc-grow" />
          {d.can_manage && (
            <Button size="small" type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setAdding(true)}>
              {t("data.addGrant")}
            </Button>
          )}
        </div>
        <DataTable
          inset
          rowKey="id"
          dataSource={d.acl}
          columns={[
            {
              title: t("data.target"),
              render: (_, a) => (
                <span className="uc-row">
                  <Icon name={a.subject.type === "user" ? "user" : "building"} size={14} />
                  <b>{a.subject.name}</b>
                  {a.subject.type === "dept" && <span className="uc-sub">{a.include_sub ? t("data.withChildren") : t("data.onlyThis")}</span>}
                  {a.subject.status === "disabled" && <Tag color="warning">{t("common.disabled")}</Tag>}
                </span>
              ),
            },
            {
              title: t("common.permissions"),
              render: (_, a) =>
                d.can_manage ? (
                  <Select
                    size="small"
                    value={a.level}
                    style={{ width: 96 }}
                    options={LEVEL_OPTS}
                    onChange={(v) => act(() => api.patch(`/data-acl/${a.id}`, { level: v }), t("data.levelChanged", { label: LEVEL[v].label }))}
                  />
                ) : (
                  <LevelTag level={a.level} />
                ),
            },
            { title: t("common.source"), render: (_, a) => <span className="uc-sub">{a.source === "api" ? t("data.byApi", { app: a.granted_app }) : `${a.granted_by ?? "—"} · ${fmtTime(a.granted_at)}`}</span> },
            {
              title: "",
              align: "right",
              width: 56,
              render: (_, a) =>
                d.can_manage && (
                  <RowActions
                    items={[
                      a.subject.type === "dept" && {
                        key: "sub",
                        label: a.include_sub ? t("grant.toOnlyThis") : t("grant.toWithChildren"),
                        onClick: () => void act(() => api.patch(`/data-acl/${a.id}`, { include_sub: !a.include_sub }), t("data.scopeChanged")),
                      },
                      { key: "remove", label: t("common.remove"), danger: true, onClick: () => void act(() => api.del(`/data-acl/${a.id}`), t("common.removed")) },
                    ]}
                  />
                ),
            },
          ]}
        />
        {d.can_manage && <div className="uc-sub" style={{ marginTop: 6 }}>{t("data.keepOwner")}</div>}

        <div className="uc-row" style={{ margin: "20px 0 8px" }}>
          <b>{t("data.effectiveUsers")}</b>
          <span className="uc-sub">{t("data.effectiveNote", { total: holders.data?.total ?? 0 })}</span>
        </div>
        <DataTable<DataHolder>
          inset
          rowKey={(h) => h.user.id}
          loading={holders.isLoading}
          error={holders.error}
          onRetry={() => void holders.refetch()}
          dataSource={holders.data?.items ?? []}
          empty={t("data.nobody")}
          pagination={pagination(holders.data?.total)}
          columns={[
            { title: t("data.person"), render: (_, h) => <PersonCell name={h.user.name} account={h.dept} /> },
            { title: t("common.permissions"), render: (_, h) => <LevelTag level={h.level} /> },
            { title: t("common.source"), render: (_, h) => <span className="uc-sub">{h.sources.map(srcText).join(t("common.listSeparator"))}</span> },
          ]}
        />
      </div>
      {adding && (
        <AddAcl
          add={(body) => api.post(`/data/${d.id}/acl`, body)}
          name={d.data_name ?? d.data_id}
          ownerHint={t("data.ownerNote")}
          digital
          onClose={() => setAdding(false)}
          onDone={refresh}
        />
      )}
    </>
  );
}

function AddAcl({
  add,
  name,
  ownerHint,
  digital = false,
  onClose,
  onDone,
}: {
  add: (body: NewAcl) => Promise<Granted>;
  name: string;
  ownerHint: string;
  digital?: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const { message } = App.useApp();
  const [level, setLevel] = useState<GrantLevel>("READ");
  const [value, setValue] = useState<SubjectValue>({ depts: [], users: [], includeSub: true });
  async function ok() {
    const subjects = toSubjects(value);
    if (!subjects.length) return message.warning(t("data.chooseTargets"));
    try {
      const r = await add({ level, subjects, include_sub: value.includeSub });
      onDone();
      message.success(t("data.added", { added: r.added, more: r.updated ? t("data.updatedMore", { updated: r.updated }) : "" }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }
  return (
    <Modal open title={t("data.addGrantTitle", { name })} onCancel={onClose} onOk={ok} okText={t("grant.action")} width={560}>
      <Space direction="vertical" style={{ width: "100%" }} size={12}>
        <div>
          <div style={{ marginBottom: 6, fontWeight: 600 }}>{t("common.permissions")}</div>
          <Radio.Group value={level} onChange={(e) => setLevel(e.target.value)} options={LEVEL_OPTS} />
          <div className="uc-sub" style={{ marginTop: 4 }}>
            {ownerHint}
          </div>
        </div>
        <SubjectPicker digital={digital} value={value} onChange={setValue} />
        <div className="uc-sub">{t("data.existingNote")}</div>
      </Space>
    </Modal>
  );
}

const TYPE_ACL_KEY = ["data-type-acl"];
const typeAclKey = (id: string) => [...TYPE_ACL_KEY, id];
const typeSubjectText = (a: TypeAcl) => (a.subject.type === "USER" ? a.subject.name : `${a.subject.name}${a.include_sub ? t("grant.withChildren") : ""}`);

export function DataTypeGrants() {
  const types = useQuery({ queryKey: ["data-types"], queryFn: () => api.get("/data-types") });
  const acls = useQuery({ queryKey: [...TYPE_ACL_KEY, "all"], queryFn: () => api.get("/data-type-acl") });
  const [open, setOpen] = useState<DataTypeInfo>();
  return (
    <Card
      title={t("data.typeGrants")}
      extra={<span className="uc-sub">{t("data.typeAbout")}</span>}
      style={{ marginBottom: 16 }}
      styles={{ body: { padding: 0 } }}
    >
      <DataTable<DataTypeInfo>
        inset
        rowKey="id"
        loading={types.isLoading}
        error={types.error}
        onRetry={() => void types.refetch()}
        dataSource={types.data ?? []}
        empty={t("data.noTypes")}
        onOpen={(d) => setOpen(d)}
        columns={[
          { title: t("data.title"), render: (_, d) => <b>{t("data.allOf", { name: d.name })}</b> },
          { title: t("common.app"), render: (_, d) => <span className="uc-muted uc-nw">{d.app}</span> },
          { title: t("data.grantTo"), render: (_, d) => acls.data && <TypeAclSummary acl={acls.data[d.id] ?? []} /> },
        ]}
      />
      <Drawer open={!!open} width={640} onClose={() => setOpen(undefined)} destroyOnHidden title={null} closable={false} styles={{ body: { padding: 0 } }}>
        {open && <TypeAclView dt={open} onClose={() => setOpen(undefined)} />}
      </Drawer>
    </Card>
  );
}

function TypeAclSummary({ acl }: { acl: TypeAcl[] }) {
  if (!acl.length) return <span className="uc-muted">{t("data.notGranted")}</span>;
  return (
    <span className="uc-row" style={{ flexWrap: "wrap", gap: 6 }}>
      {acl.slice(0, 3).map((a) => (
        <Tag key={a.id} style={{ marginInlineEnd: 0 }}>
          {typeSubjectText(a)} · {LEVEL[a.permission].label}
        </Tag>
      ))}
      {acl.length > 3 && <span className="uc-sub">{t("data.andMore", { count: acl.length })}</span>}
    </span>
  );
}

function TypeAclView({ dt, onClose }: { dt: DataTypeInfo; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [adding, setAdding] = useState(false);
  const q = useQuery({ queryKey: typeAclKey(dt.id), queryFn: () => api.get(`/data-types/${dt.id}/acl`) });
  const v = q.data;
  const refresh = () => qc.invalidateQueries({ queryKey: TYPE_ACL_KEY });

  async function act(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      message.success(ok);
    } catch (e) {
      message.error(errorText(e));
    }
    refresh();
  }

  if (!v) return <Card loading={q.isLoading}>{q.error ? errorText(q.error) : null}</Card>;
  return (
    <>
      <div className="uc-row" style={{ gap: 10, padding: "16px 20px", borderBottom: "1px solid var(--line)" }}>
        <SquareIcon icon="database" size={36} />
        <div className="uc-grow">
          <h2 style={{ margin: 0, fontSize: 17 }}>{t("data.allOf", { name: dt.name })}</h2>
          <div className="uc-sub">{v.data_type.app}</div>
        </div>
        <Button type="text" aria-label={t("common.close")} icon={<Icon name="x" />} onClick={onClose} />
      </div>
      <div style={{ padding: "16px 20px" }}>
        <Alert
          style={{ marginBottom: 12 }}
          type="info"
          showIcon
          message={t("data.typeNote", { name: dt.name })}
        />
        {!v.can_manage && <Alert style={{ marginBottom: 12 }} type="info" showIcon message={t("data.typeOwnerOnly")} />}
        <div className="uc-row" style={{ margin: "4px 0 8px" }}>
          <b>{t("grant.title")}</b>
          <span className="uc-sub">{t("data.itemCount", { count: v.acl.length })}</span>
          <div className="uc-grow" />
          {v.can_manage && (
            <Button size="small" type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setAdding(true)}>
              {t("data.addGrant")}
            </Button>
          )}
        </div>
        <DataTable<TypeAcl>
          inset
          rowKey="id"
          dataSource={v.acl}
          empty={t("data.noGrants")}
          columns={[
            {
              title: t("data.target"),
              render: (_, a) => (
                <span className="uc-row">
                  <Icon name={a.subject.type === "USER" ? "user" : "building"} size={14} />
                  <b>{a.subject.name}</b>
                  {a.subject.type === "DEPT" && <span className="uc-sub">{a.include_sub ? t("data.withChildren") : t("data.onlyThis")}</span>}
                  {a.subject.status === "disabled" && <Tag color="warning">{t("common.disabled")}</Tag>}
                </span>
              ),
            },
            {
              title: t("common.permissions"),
              render: (_, a) =>
                v.can_manage ? (
                  <Select
                    size="small"
                    value={a.permission}
                    style={{ width: 96 }}
                    options={LEVEL_OPTS}
                    onChange={(lv) => act(() => api.patch(`/data-type-acl/${a.id}`, { level: lv }), t("data.levelChanged", { label: LEVEL[lv].label }))}
                  />
                ) : (
                  <LevelTag level={a.permission} />
                ),
            },
            { title: t("common.time"), render: (_, a) => <span className="uc-sub uc-nw">{fmtTime(a.granted_at)}</span> },
            {
              title: "",
              align: "right",
              width: 56,
              render: (_, a) =>
                v.can_manage && (
                  <RowActions
                    items={[
                      a.subject.type === "DEPT" && {
                        key: "sub",
                        label: a.include_sub ? t("grant.toOnlyThis") : t("grant.toWithChildren"),
                        onClick: () => void act(() => api.patch(`/data-type-acl/${a.id}`, { include_sub: !a.include_sub }), t("data.scopeChanged")),
                      },
                      { key: "remove", label: t("common.remove"), danger: true, onClick: () => void act(() => api.del(`/data-type-acl/${a.id}`), t("common.removed")) },
                    ]}
                  />
                ),
            },
          ]}
        />
      </div>
      {adding && (
        <AddAcl
          add={(body) => api.post(`/data-types/${dt.id}/acl`, body)}
          name={t("data.allOf", { name: dt.name })}
          ownerHint={t("data.typeOwnerNote", { name: dt.name })}
          onClose={() => setAdding(false)}
          onDone={refresh}
        />
      )}
    </>
  );
}
