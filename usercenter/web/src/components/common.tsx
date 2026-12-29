"use client";

import { Icon, type IconName, PersonAvatar, useDebounced } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Checkbox, Modal, Select, type SelectProps, Space, Tag, TreeSelect, Typography } from "antd";
import { useState, type ReactNode } from "react";

import { t } from "@/i18n";
import { api, BASE_PATH } from "@/lib/api";
import { LEVEL, STATUS } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { Level, UserStatus } from "@/lib/types";


const STATUS_TAG: Record<UserStatus, string> = { active: "success", pending: "processing", locked: "warning", disabled: "default" };

export function StatusTag({ status }: { status: UserStatus | string }) {
  const s = STATUS[status as UserStatus] ?? { label: status };
  return <Tag color={STATUS_TAG[status as UserStatus] ?? "default"}>{s.label}</Tag>;
}

export function LevelTag({ level }: { level: Level }) {
  const l = LEVEL[level];
  return <Tag color={l.color}>{l.label}</Tag>;
}

export function SquareIcon({ icon, size = 36, color }: { icon: IconName; size?: number; color?: string }) {
  return (
    <span
      className="uc-sq"
      style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), ...(color ? { background: `${color}1a`, color } : {}) }}
      aria-hidden
    >
      <Icon name={icon} size={Math.round(size * 0.52)} />
    </span>
  );
}

export function AppIcon({ app, size = 36 }: { app: { icon: string | null; name: string }; size?: number }) {
  return (
    <span className="uc-sq" style={{ width: size, height: size, borderRadius: Math.round(size * 0.28), fontSize: Math.round(size * 0.5) }} aria-hidden>
      {app.icon || app.name.slice(0, 1)}
    </span>
  );
}

export function PersonCell({ name, account, digital, extra }: { name: string; account: string; digital?: boolean; extra?: ReactNode }) {
  return (
    <div className="uc-row" style={{ gap: 10 }}>
      <PersonAvatar name={name} digital={digital} />
      <div style={{ minWidth: "6em" }}>
        <div className="uc-row" style={{ gap: 6 }}>
          <b>{name}</b>
          {extra}
        </div>
        <div className="uc-sub">{account}</div>
      </div>
    </div>
  );
}

export function showOnce(modal: ReturnType<typeof Modal.useModal>[0], title: string, rows: [string, string][], warn: string) {
  const all = rows.map(([k, v]) => t("once.line", { name: k, value: v })).join("\n");
  modal.info({
    title,
    width: 540,
    icon: null,
    maskClosable: false,
    okText: t("once.saved"),
    content: (
      <div style={{ marginTop: 8 }}>
        <div className="uc-once">
          {rows.map(([k, v]) => (
            <div key={k} className="uc-once-row">
              <span className="uc-muted">{k}</span>
              <Typography.Text className="uc-mono" style={{ wordBreak: "break-all" }}>
                {v}
              </Typography.Text>
              <Typography.Text copyable={{ text: v, tooltips: [t("once.copyOne", { name: k }), t("common.copied")] }} />
            </div>
          ))}
        </div>
        <Alert type="warning" showIcon style={{ marginTop: 12 }} message={warn} />
        <CopyAll text={all} />
      </div>
    ),
  });
}

function CopyAll({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button
      style={{ marginTop: 12 }}
      icon={<Icon name={done ? "check" : "copy"} size={14} />}
      onClick={() => void navigator.clipboard.writeText(text).then(() => setDone(true))}
    >
      {done ? t("once.copied") : t("once.copyAll")}
    </Button>
  );
}

export function useLoginInfo(): (account: string, temp: string) => [string, string][] {
  const { data: me } = useMe();
  const tenantRequired = useQuery({
    queryKey: ["tenant-required"],
    queryFn: () => api.get("/auth/tenant-required"),
    staleTime: 300_000,
  });
  return (account, temp) => [
    [t("once.loginUrl"), typeof window === "undefined" ? `${BASE_PATH}/login` : `${window.location.origin}${BASE_PATH}/login`],
    ...(tenantRequired.data?.required && me ? ([[t("common.organizationCode"), me.tenant.code]] as [string, string][]) : []),
    [t("common.account"), account],
    [t("once.tempPassword"), temp],
  ];
}

export interface FlatDept {
  id: string;
  parent_id: string | null;
  name: string;
}

export interface DeptTreeNode {
  title: string;
  value: string;
  key: string;
  children: DeptTreeNode[];
}

export function buildDeptTree<T extends FlatDept>(rows: T[], label?: (d: T) => ReactNode): DeptTreeNode[] {
  const nodes = new Map<string, DeptTreeNode & { raw: T }>();
  for (const d of rows) nodes.set(d.id, { title: d.name, value: d.id, key: d.id, children: [], raw: d });
  const roots: DeptTreeNode[] = [];
  for (const d of rows) {
    const n = nodes.get(d.id)!;
    if (label) (n as unknown as { title: ReactNode }).title = label(d);
    const parent = d.parent_id ? nodes.get(d.parent_id) : undefined;
    if (parent) parent.children.push(n);
    else roots.push(n);
  }
  return roots;
}

export function useDirectoryDepts() {
  return useQuery({ queryKey: ["directory", "depts"], queryFn: () => api.get("/directory/depts") });
}

export function DeptSelect({
  value,
  onChange,
  multiple,
  placeholder,
}: {
  value?: string | string[];
  onChange?: (v: string | string[]) => void;
  multiple?: boolean;
  placeholder?: string;
}) {
  const { data = [] } = useDirectoryDepts();
  return (
    <TreeSelect
      value={value}
      onChange={onChange}
      treeData={buildDeptTree(data)}
      treeDefaultExpandAll
      multiple={multiple}
      allowClear
      showSearch
      treeNodeFilterProp="title"
      placeholder={placeholder ?? t("org.choose")}
      style={{ width: "100%" }}
    />
  );
}

export function UserSelect({
  value,
  onChange,
  multiple,
  digital,
}: {
  value?: string | string[];
  onChange?: (v: string | string[]) => void;
  multiple?: boolean;
  digital?: boolean;
}) {
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { data = [], isFetching } = useQuery({
    queryKey: ["directory", "users", q, digital ? "digital" : "human"],
    queryFn: () => api.get("/directory/users", { q, limit: 30, digital }),
  });
  const people = data.filter((u) => u.user_type !== "digital");
  const agents = data.filter((u) => u.user_type === "digital");
  const options: SelectProps["options"] = digital
    ? [
        { label: t("grant.people"), options: people.map((u) => ({ value: u.id, label: t("user.optionWithDept", { name: u.name, account: u.account, dept: u.dept }) })) },
        { label: t("common.digitalEmployee"), options: agents.map((u) => ({ value: u.id, label: t("user.digitalOption", { name: u.name, account: u.account }) })) },
      ].filter((g) => g.options.length)
    : people.map((u) => ({ value: u.id, label: t("user.optionWithDept", { name: u.name, account: u.account, dept: u.dept }) }));
  return (
    <Select
      value={value}
      onChange={onChange}
      mode={multiple ? "multiple" : undefined}
      showSearch
      filterOption={false}
      onSearch={setTyped}
      loading={isFetching}
      allowClear
      placeholder={digital ? t("user.searchWithDigital") : t("user.searchShort")}
      style={{ width: "100%" }}
      options={options}
    />
  );
}

export interface SubjectValue {
  depts: string[];
  users: string[];
  includeSub: boolean;
}

export function SubjectPicker({
  value,
  onChange,
  digital,
}: {
  value: SubjectValue;
  onChange: (v: SubjectValue) => void;
  digital?: boolean;
}) {
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <div>
        <div className="uc-muted" style={{ marginBottom: 4 }}>
          {t("grant.org")}
        </div>
        <DeptSelect multiple value={value.depts} onChange={(v) => onChange({ ...value, depts: v as string[] })} />
        <Checkbox
          style={{ marginTop: 6 }}
          checked={value.includeSub}
          onChange={(e) => onChange({ ...value, includeSub: e.target.checked })}
        >
          {t("grant.includeChildrenLong")}
        </Checkbox>
      </div>
      <div>
        <div className="uc-muted" style={{ marginBottom: 4 }}>
          {t("common.user")}
        </div>
        <UserSelect multiple digital={digital} value={value.users} onChange={(v) => onChange({ ...value, users: v as string[] })} />
      </div>
    </Space>
  );
}

export function toSubjects(v: SubjectValue): { type: "user" | "dept"; id: string }[] {
  return [...v.depts.map((id) => ({ type: "dept" as const, id })), ...v.users.map((id) => ({ type: "user" as const, id }))];
}
