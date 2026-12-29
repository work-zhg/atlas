"use client";

import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Select, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { Callers, Tags } from "@/components/common";
import { KeyForm } from "@/components/KeyForm";
import { RootDrawer } from "@/components/RootDrawer";
import { useKeyActions } from "@/components/useKeyActions";
import { useGates } from "@/lib/access";
import { api } from "@/lib/api";
import { date } from "@/lib/format";
import type { KeySummary } from "@/lib/types";

type Panel = "new" | "root" | KeySummary;

export default function KeysPage() {
  const router = useRouter();
  const { write, owner } = useGates();
  const actions = useKeyActions();
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<KeySummary["status"]>();
  const [panel, setPanel] = useState<Panel | null>(null);
  const close = () => setPanel(null);

  const list = useQuery({ queryKey: ["keys"], queryFn: () => api.get("/keys"), refetchInterval: 60_000 });
  const keys = list.data?.items ?? [];
  const kw = search.trim().toLowerCase();
  const shown = keys.filter((k) => (!status || k.status === status) && `${k.code} ${k.purpose} ${Object.keys(k.callers).join(" ")}`.toLowerCase().includes(kw));
  const pending = keys.flatMap((k) => k.pending_destroy.map((p) => ({ k, ...p }))).sort((a, b) => a.destroy_after.localeCompare(b.destroy_after));
  const next = pending[0];

  return (
    <>
      <PageHead
        title={t("key.title")}
        extra={
          <>
            <Button type="primary" icon={<Icon name="plus" />} disabled={write.disabled} title={write.title} onClick={() => setPanel("new")}>
              {t("key.new")}
            </Button>
            <RowActions items={[{ key: "root", label: t("root.title"), onClick: () => setPanel("root") }]} />
          </>
        }
      />
      {next && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("key.destroySoon", { code: next.k.code, version: next.version, date: date(next.destroy_after), more: pending.length > 1 ? t("key.pendingMore", { count: pending.length }) : "" })}
          action={<Link href={`/keys/${next.k.id}`}>{t("common.view")}</Link>}
        />
      )}
      <ListToolbar>
        <SearchInput placeholder={t("key.search")} value={search} onChange={setSearch} />
        <Select
          allowClear
          aria-label={t("common.status")}
          placeholder={t("common.allStatuses")}
          style={{ width: 130 }}
          value={status}
          onChange={setStatus}
          options={[
            { value: "enabled", label: t("key.on") },
            { value: "disabled", label: t("key.off") },
          ]}
        />
      </ListToolbar>
      <DataTable<KeySummary>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={shown}
        pagination={LOCAL_PAGING}
        onOpen={(k) => router.push(`/keys/${k.id}`)}
        empty={kw || status ? t("key.noMatch") : t("key.none")}
        columns={[
          { title: t("common.key"), minWidth: 220, render: (_, k) => <NameCell name={k.code} sub={k.purpose} /> },
          { title: t("key.callers"), minWidth: 220, render: (_, k) => <Callers codes={Object.keys(k.callers)} /> },
          { title: t("key.primary"), width: 90, render: (_, k) => `v${k.primary_version}` },
          {
            title: t("common.status"),
            width: 170,
            render: (_, k) => (
              <Tags>
                {k.status === "enabled" ? <Tag color="success">{t("key.on")}</Tag> : <Tag>{t("key.off")}</Tag>}
                {k.pending_destroy.length > 0 && <Tag color="error">{t("key.hasPending")}</Tag>}
              </Tags>
            ),
          },
          { title: t("key.nextRotation"), width: 130, render: (_, k) => date(k.next_rotation) },
          {
            title: t("common.actions"),
            width: 110,
            render: (_, k) => {
              const enabled = k.status === "enabled";
              return (
                <RowActions
                  items={[
                    enabled
                      ? { key: "rotate", label: t("key.rotate"), primary: true, disabled: write.disabled, hint: write.title, onClick: () => actions.rotate(k) }
                      : { key: "enable", label: t("common.enable"), primary: true, disabled: owner.disabled, hint: owner.title, onClick: () => void actions.enable(k) },
                    { key: "edit", label: t("common.edit"), disabled: write.disabled, hint: write.title, onClick: () => setPanel(k) },
                    enabled && { key: "disable", label: t("common.disable"), danger: true, disabled: owner.disabled, hint: owner.title, onClick: () => actions.disable(k) },
                  ]}
                />
              );
            },
          },
        ]}
      />
      {panel === "root" && <RootDrawer onClose={close} />}
      {panel === "new" && <KeyForm initial={null} callers={list.data?.callers ?? []} onClose={close} />}
      {panel && typeof panel === "object" && <KeyForm initial={panel} callers={[]} onClose={close} />}
    </>
  );
}
