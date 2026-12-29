"use client";

import { DataTable, ErrorBox, errorText, Icon, PageHead, PersonAvatar, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, App, Button, Card, Empty, Modal, Segmented, Space, Switch, Tree } from "antd";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  buildDeptTree,
  SquareIcon,
  StatusTag,
  useDirectoryDepts,
  UserSelect,
} from "@/components/common";
import { useGrantMutations } from "@/components/grantActions";
import { CheckOption, RoleChecks, usePositions } from "@/components/grantPickers";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { useCan } from "@/lib/session";
import type { GrantRow } from "@/lib/types";

type Subject = { type: "user" | "dept"; id: string };

function parseSubject(raw: string | null): Subject | null {
  if (!raw) return null;
  const [type, id] = raw.split(":");
  return (type === "user" || type === "dept") && id ? { type, id } : null;
}

export default function GrantsPage() {
  return (
    <Suspense>
      <BySubject />
    </Suspense>
  );
}

function BySubject() {
  const params = useSearchParams();
  const initial = parseSubject(params.get("subject"));
  const [mode, setMode] = useState<"dept" | "user">(initial?.type ?? "dept");
  const [subject, setSubject] = useState<Subject | null>(initial);
  const depts = useDirectoryDepts();
  const rootId = depts.data?.find((d) => !d.parent_id)?.id;
  const current = subject ?? (mode === "dept" && rootId ? { type: "dept" as const, id: rootId } : null);
  const treeData = useMemo(
    () =>
      buildDeptTree(depts.data ?? [], (d) => (
        <span className="uc-row" style={{ gap: 6 }}>
          <Icon name={d.parent_id ? "folder" : "building"} size={15} style={{ color: "var(--fg-4)" }} />
          {d.name}
        </span>
      )),
    [depts.data],
  );
  return (
    <>
      <PageHead title={t("grant.title")} sub={t("grant.byTarget")} />
      <div className="uc-split">
        <div className="uc-panel">
          <div className="uc-panel-head">
            <Segmented
              block
              style={{ flex: 1 }}
              value={mode}
              onChange={(v) => (setMode(v as "dept" | "user"), setSubject(null))}
              options={[
                { value: "dept", label: t("grant.org") },
                { value: "user", label: t("grant.people") },
              ]}
            />
          </div>
          <div className="uc-panel-body">
            {mode === "dept" ? (
              depts.isLoadingError ? (
                <ErrorBox error={depts.error} onRetry={() => void depts.refetch()} />
              ) : treeData.length > 0 && (
                <Tree
                  blockNode
                  treeData={treeData}
                  defaultExpandAll
                  selectedKeys={current?.type === "dept" ? [current.id] : []}
                  onSelect={(k) => k[0] && setSubject({ type: "dept", id: String(k[0]) })}
                />
              )
            ) : (
              <div style={{ padding: 4 }}>
                <UserSelect digital value={current?.type === "user" ? current.id : undefined} onChange={(v) => v && setSubject({ type: "user", id: v as string })} />
                <div className="uc-sub" style={{ marginTop: 8 }}>
                  {t("grant.searchHint")}
                </div>
              </div>
            )}
          </div>
        </div>
        {current ? (
          <SubjectPanel subject={current} onJump={(s) => (setMode(s.type), setSubject(s))} />
        ) : (
          <Card>{mode === "user" ? <Empty description={t("grant.pickPerson")} /> : <Empty description={t("grant.pickDept")} />}</Card>
        )}
      </div>
    </>
  );
}

function SubjectPanel({ subject, onJump }: { subject: Subject; onJump: (s: Subject) => void }) {
  const can = useCan();
  const actions = useGrantMutations();
  const [adding, setAdding] = useState<null | "role" | "position">(null);
  const data = useQuery({
    queryKey: ["subject-grants", subject.type, subject.id],
    queryFn: () => api.get(`/subjects/${subject.type}/${subject.id}/grants`),
  });
  const depts = useDirectoryDepts();
  const user = useQuery({
    queryKey: ["user", subject.id],
    queryFn: () => api.get(`/users/${subject.id}`),
    enabled: subject.type === "user" && can("user:view"),
  });
  const dept = depts.data?.find((d) => d.id === subject.id);
  const deptPath = (() => {
    const byId = new Map((depts.data ?? []).map((d) => [d.id, d]));
    const out: string[] = [];
    for (let cur = dept ? byId.get(dept.parent_id ?? "") : undefined; cur; cur = cur.parent_id ? byId.get(cur.parent_id) : undefined) out.unshift(cur.name);
    return out;
  })();
  const own = data.data?.own ?? [];
  const inherited = data.data?.inherited ?? [];
  const digital = user.data?.user_type === "digital";

  const table = (kind: "role" | "position") => {
    const rows = [...own, ...inherited].filter((g) => g.kind === kind);
    return (
      <DataTable<GrantRow>
        inset
        rowKey="id"
        loading={data.isLoading}
        error={data.error}
        onRetry={() => void data.refetch()}
        dataSource={rows}
        empty={kind === "role" ? t("grant.noRoles") : t("grant.noPositions")}
        columns={[
          {
            title: kind === "role" ? t("common.role") : t("position.one"),
            render: (_, g) => (
              <>
                <b>{g.target.name}</b>
                <div className="uc-sub">{kind === "role" ? g.target.app : <span className="uc-mono">{g.target.code}</span>}</div>
              </>
            ),
          },
          {
            title: t("common.source"),
            render: (_, g) => (
              <>
                <span>
                  {own.includes(g) ? (
                    subject.type === "dept" ? (
                      t("grant.thisDept", { scope: g.include_sub ? t("grant.includeChildren") : t("data.onlyThis") })
                    ) : (
                      t("grant.direct")
                    )
                  ) : (
                    <>
                      {t("grant.inheritedFrom")} <a onClick={() => onJump({ type: "dept", id: g.subject.id })}>{g.subject.name}</a>
                      {g.include_sub ? t("grant.withChildren") : ""}
                    </>
                  )}
                </span>
                <div className="uc-sub">
                  {g.granted_by ?? t("app.system")} · {fmtTime(g.granted_at)}
                </div>
              </>
            ),
          },
          {
            title: "",
            align: "right",
            render: (_, g) =>
              own.includes(g) ? (
                can("grant:manage") && (
                  <RowActions
                    items={[
                      g.subject.type === "dept" && {
                        key: "sub",
                        label: g.include_sub ? t("grant.toOnlyThis") : t("grant.toWithChildren"),
                        onClick: () => actions.toggleSub(g),
                      },
                      { key: "revoke", label: t("common.revoke"), danger: true, onClick: () => actions.revoke(g) },
                    ]}
                  />
                )
              ) : (
                <span className="uc-sub uc-nw">{t("grant.manageAtSource")}</span>
              ),
          },
        ]}
      />
    );
  };

  const hint =
    subject.type === "dept"
      ? t("grant.deptNote")
      : digital
        ? t("grant.digitalNote")
        : t("grant.userNote");

  return (
    <Space direction="vertical" size={14} style={{ width: "100%", minWidth: 0 }}>
      <Card>
        <div className="uc-row" style={{ gap: 12 }}>
          {subject.type === "dept" ? (
            <>
              <SquareIcon icon="building" size={40} />
              <div className="uc-grow">
                <div className="uc-sub">{deptPath.join(" / ") || t("org.root")}</div>
                <h2 style={{ margin: 0, fontSize: 18 }}>{dept?.name}</h2>
              </div>
            </>
          ) : (
            <>
              <PersonAvatar name={user.data?.name ?? "?"} size={40} digital={digital} />
              <div className="uc-grow">
                <div className="uc-row">
                  <h2 style={{ margin: 0, fontSize: 18 }}>{user.data?.name ?? t("common.user")}</h2>
                  {user.data && <StatusTag status={user.data.status} />}
                </div>
                <div className="uc-sub">
                  {user.data?.account} · {digital ? t("org.leaderIs", { name: user.data?.owner?.name ?? "—" }) : user.data?.dept_path?.join(" / ")}
                </div>
              </div>
            </>
          )}
          {can("grant:manage") && (
            <Space>
              <Button icon={<Icon name="briefcase" size={14} />} onClick={() => setAdding("position")}>
                {t("grant.addPosition")}
              </Button>
              <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setAdding("role")}>
                {t("grant.addRole")}
              </Button>
            </Space>
          )}
        </div>
        <div className="uc-sub" style={{ marginTop: 10 }}>
          {hint}
        </div>
      </Card>
      <Card size="small" title={t("position.title")} extra={<span className="uc-sub">{t("grant.defaultRolesNote")}</span>} styles={{ body: { padding: 0 } }}>
        {table("position")}
      </Card>
      <Card size="small" title={t("role.title")} styles={{ body: { padding: 0 } }}>
        {table("role")}
      </Card>
      {subject.type === "user" && can("user:view") && (
        <div style={{ textAlign: "right" }}>
          <Link href={`/${digital ? "digital" : "users"}/${subject.id}`}>{t("grant.seeEffective")}</Link>
        </div>
      )}
      {adding && (
        <GrantItemsModal
          kind={adding}
          subject={subject}
          subjectName={subject.type === "dept" ? (dept?.name ?? "") : (user.data?.name ?? "")}
          granted={own.filter((g) => g.kind === adding).map((g) => g.target.id)}
          onClose={() => setAdding(null)}
          onDone={actions.refresh}
        />
      )}
    </Space>
  );
}

function GrantItemsModal({
  kind,
  subject,
  subjectName,
  granted,
  onClose,
  onDone,
}: {
  kind: "role" | "position";
  subject: Subject;
  subjectName: string;
  granted: string[];
  onClose: () => void;
  onDone: () => void;
}) {
  const { message } = App.useApp();
  const [ids, setIds] = useState<string[]>([]);
  const [includeSub, setIncludeSub] = useState(true);
  const positions = usePositions(kind === "position");
  async function ok() {
    if (!ids.length) return message.warning(kind === "role" ? t("grant.chooseRoles") : t("grant.choosePositions"));
    try {
      const r = await api.post("/grants", { kind, target_ids: ids, subjects: [subject], include_sub: includeSub });
      onDone();
      message.success(t("grant.added", { count: r.added }));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  }
  return (
    <Modal open title={`${kind === "role" ? t("grant.addRole") : t("grant.addPosition")} · ${subjectName}`} onCancel={onClose} onOk={ok} okText={t("grant.title")} width={600}>
      {subject.type === "dept" && (
        <Alert
          style={{ marginBottom: 12 }}
          type="info"
          message={
            <span className="uc-row">
              <span className="uc-grow">
                <b>{t("grant.includeChildren")}</b>
                <span className="uc-sub" style={{ marginLeft: 8 }}>
                  {t("grant.includeChildrenNote")}
                </span>
              </span>
              <Switch size="small" checked={includeSub} onChange={setIncludeSub} />
            </span>
          }
        />
      )}
      {kind === "role" ? (
        <RoleChecks value={ids} onChange={setIds} disabled={granted} />
      ) : (
        <div style={{ maxHeight: 360, overflow: "auto" }}>
          {(positions.data ?? []).map((p) => (
            <CheckOption
              key={p.id}
              checked={ids.includes(p.id)}
              granted={granted.includes(p.id)}
              onChange={(on) => setIds(on ? [...ids, p.id] : ids.filter((x) => x !== p.id))}
              name={p.name}
              desc={t("position.defaultRolesAre", { roles: p.roles.map((r) => `${r.app} · ${r.name}`).join(t("common.listSeparator")) || t("common.none") })}
            />
          ))}
          {!positions.data?.length && <Empty description={t("position.noneYet")} />}
        </div>
      )}
    </Modal>
  );
}
