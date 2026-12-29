"use client";

import {
  CountFilter,
  DataTable,
  Icon,
  ListToolbar,
  PAGE_SIZE,
  PageHead,
  type RowAction,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { DeptSelect, PersonCell, StatusTag } from "@/components/common";
import { UserForm } from "@/components/UserForm";
import { useUserActions } from "@/components/userActions";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { useCan, useMe } from "@/lib/session";
import type { Person, PersonCounts } from "@/lib/types";

export default function UsersPage() {
  const can = useCan();
  const router = useRouter();
  const { data: me } = useMe();
  const [status, setStatus] = useState("all");
  const [dept, setDept] = useState<string>();
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${status} ${dept} ${q}`);
  const [form, setForm] = useState<{ open: boolean; user?: Person | null }>({ open: false });
  const filtered = !!q || !!dept || status !== "all";
  const actions = useUserActions();
  const list = useQuery({
    queryKey: ["users", status, dept, q, page],
    queryFn: () => api.get("/users", { status, dept_id: dept, q, page, size: PAGE_SIZE }),
  });
  const tab = (key: keyof PersonCounts, label: string) => ({ value: key, label, count: list.data?.counts[key] ?? 0 });

  const items = (u: Person): (RowAction | false)[] => [
    can("user:edit") && { key: "edit", label: t("common.edit"), primary: true, onClick: () => setForm({ open: true, user: u }) },
    can("grant:view") && { key: "grant", icon: <Icon name="shield" size={14} />, label: t("grant.title"), onClick: () => router.push(`/perm/grants?subject=user:${u.id}`) },
    can("user:reset_pwd") && u.status !== "disabled" && { key: "reset", icon: <Icon name="key" size={14} />, label: t("user.resetPassword"), onClick: () => actions.reset(u) },
    can("user:disable") && u.status === "locked" && { key: "unlock", icon: <Icon name="unlock" size={14} />, label: t("user.unlock"), onClick: () => void actions.unlock(u) },
    can("user:disable") && u.status === "disabled" && { key: "enable", icon: <Icon name="check" size={14} />, label: t("common.enable"), onClick: () => void actions.enable(u) },
    can("user:disable") &&
      u.status !== "disabled" && {
        key: "disable",
        icon: <Icon name="ban" size={14} />,
        label: u.id === me?.user.id ? t("user.cantDisableSelf") : t("common.disable"),
        danger: true,
        disabled: u.id === me?.user.id,
        onClick: () => actions.disable(u),
      },
  ];

  return (
    <>
      <PageHead
        title={t("grant.people")}
        sub={t("user.about")}
        extra={
          can("user:create") && (
            <Button type="primary" icon={<Icon name="userPlus" size={14} />} onClick={() => setForm({ open: true, user: null })}>
              {t("user.new")}
            </Button>
          )
        }
      />
      <ListToolbar>
        <SearchInput placeholder={t("user.search")} value={typed} onChange={setTyped} />
        <CountFilter
          value={status}
          onChange={setStatus}
          options={[tab("all", t("common.all")), tab("active", t("common.normal")), tab("pending", t("user.pending")), tab("locked", t("user.locked")), tab("disabled", t("common.disabled"))]}
        />
        <div style={{ width: 220 }}>
          <DeptSelect value={dept} onChange={(v) => setDept(v as string | undefined)} placeholder={t("org.all")} />
        </div>
      </ListToolbar>
      <DataTable<Person>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items ?? []}
        empty={filtered ? t("user.noMatch") : t("user.none")}
        onOpen={(u) => router.push(`/users/${u.id}`)}
        pagination={pagination(list.data?.total)}
        columns={[
          {
            title: t("common.user"),
            render: (_, u) => <PersonCell name={u.name} account={u.account} extra={u.uc_roles?.map((r) => <Tag key={r} color="purple">{r}</Tag>)} />,
          },
          { title: t("common.department"), render: (_, u) => <span style={{ fontSize: 13 }}>{u.dept_path?.slice(1).join(" / ") || u.dept_path?.[0]}</span> },
          { title: t("position.title"), render: (_, u) => u.positions?.join(t("common.listSeparator")) || <span className="uc-muted">—</span> },
          {
            title: t("common.status"),
            render: (_, u) => (
              <>
                <StatusTag status={u.status} />
                {u.disabled_reason && <div className="uc-sub">{u.disabled_reason}</div>}
              </>
            ),
          },
          { title: t("user.lastSignIn"), render: (_, u) => <span className="uc-muted uc-nw">{u.last_login_at ? fmtTime(u.last_login_at) : t("user.neverSignedIn")}</span> },
          {
            title: "",
            align: "right",
            render: (_, u) => <RowActions items={items(u)} />,
          },
        ]}
      />
      <UserForm open={form.open} user={form.user} onClose={() => setForm({ open: false })} />
    </>
  );
}
