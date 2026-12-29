"use client";

import {
  CountFilter,
  DataTable,
  ListToolbar,
  PAGE_SIZE,
  PageHead,
  PersonAvatar,
  RowActions,
  SearchInput,
  useDebounced,
  usePaging,
} from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { PersonCell, StatusTag } from "@/components/common";
import { useUserActions } from "@/components/userActions";
import { api } from "@/lib/api";
import { useCan } from "@/lib/session";
import type { Person, PersonCounts } from "@/lib/types";

export default function DigitalPage() {
  const can = useCan();
  const router = useRouter();
  const [status, setStatus] = useState("all");
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${status} ${q}`);
  const actions = useUserActions();
  const list = useQuery({
    queryKey: ["users", "digital", status, q, page],
    queryFn: () => api.get("/users", { type: "digital", status, q, page, size: PAGE_SIZE }),
  });
  const tab = (key: keyof PersonCounts, label: string) => ({ value: key, label, count: list.data?.counts[key] ?? 0 });
  return (
    <>
      <PageHead
        title={t("common.digitalEmployees")}
        sub={t("digital.about")}
      />
      <ListToolbar>
        <SearchInput placeholder={t("digital.search")} value={typed} onChange={setTyped} />
        <CountFilter value={status} onChange={setStatus} options={[tab("all", t("common.all")), tab("active", t("common.normal")), tab("disabled", t("common.disabled"))]} />
      </ListToolbar>
      <DataTable<Person>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items ?? []}
        empty={q || status !== "all" ? t("digital.noMatch") : t("digital.none")}
        onOpen={(u) => router.push(`/digital/${u.id}`)}
        pagination={pagination(list.data?.total)}
        columns={[
          { title: t("common.digitalEmployee"), render: (_, u) => <PersonCell digital name={u.name} account={u.account} /> },
          {
            title: t("dept.leader"),
            render: (_, u) =>
              u.owner ? (
                <span className="uc-row">
                  <PersonAvatar name={u.owner.name} size={22} />
                  {u.owner.name}
                  {u.owner.status === "disabled" && <Tag color="warning">{t("digital.ownerDisabled")}</Tag>}
                </span>
              ) : (
                "—"
              ),
          },
          { title: t("digital.sourceApp"), render: (_, u) => u.source_app?.name ?? "—" },
          { title: t("common.notes"), minWidth: 160, render: (_, u) => u.description || <span className="uc-muted">—</span> },
          { title: t("position.title"), minWidth: 120, render: (_, u) => u.positions?.join(t("common.listSeparator")) || <span className="uc-muted">—</span> },
          { title: t("common.status"), render: (_, u) => <StatusTag status={u.status} /> },
          {
            title: "",
            align: "right",
            render: (_, u) => (
              <RowActions
                items={[
                  can("user:disable") && u.status === "disabled" && { key: "enable", label: t("common.enable"), primary: true, onClick: () => void actions.enable(u) },
                  can("user:disable") && u.status !== "disabled" && { key: "disable", label: t("common.disable"), danger: true, onClick: () => actions.disable(u) },
                ]}
              />
            ),
          },
        ]}
      />
    </>
  );
}
