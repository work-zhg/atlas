"use client";

import { DataTable, errorText, Rich } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Radio, Select, Space, Tag, TreeSelect, Typography } from "antd";
import { useMemo, useState } from "react";

import { t } from "@/i18n";
import { type Dataset, type DirDept, type KbGrant, type KbLevel, LEVEL_LABEL, directory, kbApi, useGrants } from "./api";

type Level = Exclude<KbLevel, "NONE">;
const LEVEL_OPTS = (["READ", "WRITE", "OWNER"] as const).map((l) => ({ value: l, label: LEVEL_LABEL[l] }));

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

export function SharingTab({ ds }: { ds: Dataset }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const grants = useGrants(ds.id);
  const depts = useQuery({ queryKey: ["directory", "depts"], queryFn: directory.depts, staleTime: 60_000 });
  const [q, setQ] = useState("");
  const users = useQuery({
    queryKey: ["directory", "users", q, "digital"],
    queryFn: () => directory.users(q, true),
    staleTime: 30_000,
  });
  const [level, setLevel] = useState<Level>("READ");
  const [pickedUsers, setPickedUsers] = useState<string[]>([]);
  const [pickedDepts, setPickedDepts] = useState<string[]>([]);
  const [includeSub, setIncludeSub] = useState(true);
  const tree = useMemo(() => deptTree(depts.data ?? []), [depts.data]);
  const people = (users.data ?? []).filter((u) => u.user_type !== "digital");
  const agents = (users.data ?? []).filter((u) => u.user_type === "digital");
  const pickedAgent = pickedUsers.some((id) => agents.some((a) => a.id === id));
  const g = grants.data;
  const manage = !!g?.can_manage;

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["kb", "grants", ds.id] });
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
    await act(() => kbApi.addGrants(ds.id, { level, subjects, include_sub: includeSub }), t("share.shared"));
    setPickedUsers([]);
    setPickedDepts([]);
  }

  return (
    <Space direction="vertical" size={16} style={{ width: "100%", maxWidth: 820 }}>
      <Typography.Text type="secondary">
        <Rich>{t.rich("sharing.intro", { level: <Tag>{LEVEL_LABEL[g?.my_level ?? "NONE"]}</Tag> })}</Rich>
      </Typography.Text>
      <DataTable<KbGrant>
        inset
        rowKey="id"
        loading={grants.isLoading}
        dataSource={g?.data ?? []}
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
                  onChange={(v) => act(() => kbApi.updateGrant(ds.id, r.id, { level: v }), t("share.changed"))}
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
                <Button type="link" size="small" danger onClick={() => act(() => kbApi.revokeGrant(ds.id, r.id), t("common.removed"))}>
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
              placeholder={t("sharing.search")}
              style={{ width: "100%" }}
              value={pickedUsers}
              onChange={setPickedUsers}
              options={[
                { label: t("sharing.people"), options: people.map((u) => ({ value: u.id, label: t("common.nameWithAccount", { name: u.name, account: u.account }) })) },
                {
                  label: t("sharing.digitalEmployees"),
                  options: agents.map((u) => ({ value: u.id, label: t("common.nameWithAccount", { name: u.name, account: u.account }) })),
                },
              ].filter((g) => g.options.length)}
            />
            {pickedAgent && (
              <Alert
                type="warning"
                showIcon
                message={t("sharing.employeeNote")}
                description={t("sharing.employeeWarning")}
              />
            )}
            <Button type="primary" onClick={add}>
              {t("share.share")}
            </Button>
          </Space>
        </Card>
      )}
    </Space>
  );
}
