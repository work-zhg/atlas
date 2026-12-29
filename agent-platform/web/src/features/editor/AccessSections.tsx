"use client";

import { DataTable, errorText } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Descriptions, Radio, Select, Space, Switch, Tag, TreeSelect, Typography } from "antd";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  type AgentGrant,
  type AgentLevel,
  agentGrantsApi,
  useAgentGrants,
  useAgentIdentity,
  useSetAuthSubject,
} from "@/api/agents";
import type { AgentDetail, AuthSubject } from "@/api/types";
import { type DirDept, directory } from "@/features/knowledge/api";

export const AUTH_SUBJECT_META: Record<AuthSubject, { label: string; desc: string }> = {
  user: {
    label: t("access.asUser"),
    desc: t("access.asUserHint"),
  },
  agent: {
    label: t("access.asAgent"),
    desc: t("access.asAgentHint"),
  },
};

const LEVEL_LABEL: Record<AgentLevel, string> = { READ: t("picker.use"), WRITE: t("common.edit"), OWNER: t("access.owner") };
const LEVEL_OPTS = (["READ", "WRITE", "OWNER"] as const).map((l) => ({ value: l, label: LEVEL_LABEL[l] }));

export function AuthSubjectPicker({
  value,
  onChange,
  disabled,
}: {
  value: AuthSubject;
  onChange: (v: AuthSubject) => void;
  disabled?: boolean;
}) {
  return (
    <Radio.Group
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value as AuthSubject)}
      style={{ display: "flex", flexDirection: "column", gap: 8 }}
    >
      {(Object.keys(AUTH_SUBJECT_META) as AuthSubject[]).map((k) => (
        <Radio key={k} value={k}>
          <b>{AUTH_SUBJECT_META[k].label}</b>
          <div style={{ fontSize: 12, color: "var(--fg-3)", marginTop: 2 }}>{AUTH_SUBJECT_META[k].desc}</div>
        </Radio>
      ))}
    </Radio.Group>
  );
}

export function AuthSubjectSwitch({ detail }: { detail: AgentDetail }) {
  const { modal, message } = App.useApp();
  const setSubject = useSetAuthSubject(detail.id);
  const current = detail.auth_subject;
  const isOwner = detail.my_level === "OWNER";
  const next: AuthSubject = current === "agent" ? "user" : "agent";

  const confirm = () =>
    modal.confirm({
      title: t("access.confirmSwitch", { label: AUTH_SUBJECT_META[next].label }),
      content:
        next === "agent"
          ? t("access.toAgentNote")
          : t("access.toUserNote"),
      onOk: async () => {
        try {
          await setSubject.mutateAsync(next);
          message.success(t("access.switched"));
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <Space direction="vertical" size={6}>
      <Space>
        <Tag color={current === "agent" ? "purple" : "blue"}>{AUTH_SUBJECT_META[current].label}</Tag>
        {isOwner && (
          <Button size="small" onClick={confirm} loading={setSubject.isPending}>
            {t("access.switchTo", { label: AUTH_SUBJECT_META[next].label })}
          </Button>
        )}
      </Space>
      <span style={{ fontSize: 12, color: "var(--fg-3)" }}>{AUTH_SUBJECT_META[current].desc}</span>
    </Space>
  );
}

export function IdentityPanel({ agentId }: { agentId: string }) {
  const q = useAgentIdentity(agentId);
  const ident = q.data;
  if (q.error) return <Alert type="warning" showIcon message={errorText(q.error, t("access.employeeUnavailable"))} />;
  if (!ident) return null;
  const de = ident.digital_employee;
  return (
    <Space direction="vertical" size={10} style={{ width: "100%" }}>
      {ident.notices.map((n) => (
        <Alert key={n} type="warning" showIcon message={n} />
      ))}
      <Descriptions size="small" column={1} bordered>
        <Descriptions.Item label={t("common.digitalEmployee")}>
          {de ? (
            <Space>
              <span>{de.name ?? "—"}</span>
              <Typography.Text type="secondary" copyable={{ text: de.id }}>
                {de.account ?? de.id}
              </Typography.Text>
              <Tag color={de.status === "disabled" ? undefined : "success"}>{de.status === "disabled" ? t("common.disabled") : t("access.inUse")}</Tag>
            </Space>
          ) : (
            <Typography.Text type="secondary">{t("access.notCreated")}</Typography.Text>
          )}
        </Descriptions.Item>
        <Descriptions.Item label={t("access.selectedCollections")}>
          {ident.knowledge.length === 0 ? (
            <Typography.Text type="secondary">{t("access.none")}</Typography.Text>
          ) : (
            <Space wrap>
              {ident.knowledge.map((k) => (
                <Tag key={k.id} color={k.readable === false ? "error" : k.readable ? "success" : undefined}>
                  {k.name ?? k.id}
                  {k.readable === false && t("access.employeeCantUse")}
                </Tag>
              ))}
            </Space>
          )}
        </Descriptions.Item>
      </Descriptions>
      {ident.auth_subject === "user" && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {t("access.asUserNote")}
        </Typography.Text>
      )}
    </Space>
  );
}

interface DeptNode {
  title: string;
  value: string;
  children: DeptNode[];
}

function deptTree(rows: DirDept[]): DeptNode[] {
  const byParent = new Map<string | null, DirDept[]>();
  for (const d of rows) byParent.set(d.parent_id, [...(byParent.get(d.parent_id) ?? []), d]);
  const build = (parent: string | null): DeptNode[] =>
    (byParent.get(parent) ?? []).map((d) => ({ title: d.name, value: d.id, children: build(d.id) }));
  return build(null);
}

export function SharingPanel({ detail }: { detail: AgentDetail }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const grants = useAgentGrants(detail.id);
  const manage = grants.data?.my_level === "OWNER";
  const depts = useQuery({ queryKey: ["directory", "depts"], queryFn: directory.depts, staleTime: 60_000, enabled: manage });
  const [q, setQ] = useState("");
  const users = useQuery({
    queryKey: ["directory", "users", q],
    queryFn: () => directory.users(q),
    staleTime: 30_000,
    enabled: manage,
  });
  const [level, setLevel] = useState<AgentLevel>("READ");
  const [pickedUsers, setPickedUsers] = useState<string[]>([]);
  const [pickedDepts, setPickedDepts] = useState<string[]>([]);
  const [includeSub, setIncludeSub] = useState(true);
  const tree = useMemo(() => deptTree(depts.data ?? []), [depts.data]);
  const root = (depts.data ?? []).find((d) => !d.parent_id);
  const everyone = (grants.data?.data ?? []).find(
    (g) => g.subject.type === "DEPT" && g.subject.id === root?.id && g.include_sub,
  );

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["agents", "grants", detail.id] });
      message.success(ok);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  async function add() {
    const subjects = [
      ...pickedDepts.map((id) => ({ type: "dept" as const, id })),
      ...pickedUsers.map((id) => ({ type: "user" as const, id })),
    ];
    if (!subjects.length) return message.warning(t("share.subjectRequired"));
    await act(() => agentGrantsApi.add(detail.id, { level, subjects, include_sub: includeSub }), t("share.shared"));
    setPickedUsers([]);
    setPickedDepts([]);
  }

  return (
    <Space direction="vertical" size={12} style={{ width: "100%" }}>
      {manage && root && (
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ flex: 1 }}>
            <b>{t("share.everyone")}</b>
            <div style={{ fontSize: 12.5, color: "var(--fg-3)" }}>{t("share.everyoneHint")}</div>
          </div>
          <Switch
            checked={!!everyone}
            onChange={(on) =>
              act(
                () =>
                  on
                    ? agentGrantsApi.add(detail.id, {
                        level: "READ",
                        subjects: [{ type: "dept", id: root.id }],
                        include_sub: true,
                      })
                    : agentGrantsApi.revoke(detail.id, everyone!.id),
                on ? t("share.opened") : t("share.closed"),
              )
            }
          />
        </div>
      )}
      {detail.auth_subject === "agent" && (
        <Alert
          type="warning"
          showIcon
          message={t("share.asAgentWarning")}
        />
      )}
      <DataTable<AgentGrant>
        inset
        rowKey="id"
        loading={grants.isLoading}
        dataSource={grants.data?.data ?? []}
        columns={[
          {
            title: t("share.subject"),
            render: (_, r) =>
              r.subject.type === "USER" ? (
                <Space>
                  <b>
                    {r.subject.user_type === "digital" && "🤖 "}
                    {r.subject.name ?? r.subject.id}
                  </b>
                  {r.subject.account && <span style={{ color: "var(--fg-3)" }}>{r.subject.account}</span>}
                  {r.subject.status === "disabled" && <Tag>{t("common.disabled")}</Tag>}
                </Space>
              ) : (
                <b>🏢 {r.subject.name ?? r.subject.id}</b>
              ),
          },
          {
            title: t("common.permissions"),
            render: (_, r) =>
              manage ? (
                <Select
                  size="small"
                  value={r.permission}
                  style={{ width: 100 }}
                  options={LEVEL_OPTS}
                  onChange={(v) => act(() => agentGrantsApi.update(detail.id, r.id, { level: v }), t("share.changed"))}
                />
              ) : (
                <Tag>{LEVEL_LABEL[r.permission]}</Tag>
              ),
          },
          { title: t("common.scope"), render: (_, r) => (r.subject.type === "USER" ? t("share.onlyPerson") : r.include_sub ? t("share.withSubDepartments") : t("share.onlyDepartment")) },
          {
            title: "",
            align: "right",
            render: (_, r) =>
              manage && (
                <Button type="link" size="small" danger onClick={() => act(() => agentGrantsApi.revoke(detail.id, r.id), t("common.removed"))}>
                  {t("common.remove")}
                </Button>
              ),
          },
        ]}
      />
      {manage && (
        <Card size="small" title={t("share.add")}>
          <Space direction="vertical" style={{ width: "100%" }}>
            <Radio.Group value={level} onChange={(e) => setLevel(e.target.value)} options={LEVEL_OPTS} />
            <TreeSelect
              multiple
              allowClear
              treeDefaultExpandAll
              placeholder={t("share.chooseDepartment")}
              style={{ width: "100%" }}
              value={pickedDepts}
              onChange={setPickedDepts}
              treeData={tree}
            />
            <Checkbox checked={includeSub} onChange={(e) => setIncludeSub(e.target.checked)}>
              {t("share.includeSub")}
            </Checkbox>
            <Select
              mode="multiple"
              showSearch
              filterOption={false}
              onSearch={setQ}
              placeholder={t("share.searchPeople")}
              style={{ width: "100%" }}
              value={pickedUsers}
              onChange={setPickedUsers}
              options={(users.data ?? []).map((u) => ({ value: u.id, label: t("common.nameWithAccount", { name: u.name, account: u.account }) }))}
            />
            <Button type="primary" onClick={add}>
              {t("share.share")}
            </Button>
          </Space>
        </Card>
      )}
    </Space>
  );
}
