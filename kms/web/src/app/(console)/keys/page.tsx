"use client";

import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Select, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Callers, Tags } from "@/components/common";
import { KeyForm } from "@/components/KeyForm";
import { RootDrawer } from "@/components/RootDrawer";
import { SettingsDrawer } from "@/components/SettingsDrawer";
import { useKeyActions } from "@/components/useKeyActions";
import { api } from "@/lib/api";
import { date } from "@/lib/format";
import { guard, levelOf, useMe } from "@/lib/session";
import type { KeySummary } from "@/lib/types";

type Panel = "new" | "root" | "settings" | KeySummary;

export default function KeysPage() {
  const router = useRouter();
  const { data: me } = useMe();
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
  const create = guard(levelOf(me), "WRITE");

  return (
    <>
      <PageHead
        title="密钥"
        extra={
          <>
            <Button type="primary" icon={<Icon name="plus" />} disabled={create.disabled} title={create.title} onClick={() => setPanel("new")}>
              新建密钥
            </Button>
            <RowActions
              items={[
                { key: "root", label: "根密钥", onClick: () => setPanel("root") },
                { key: "settings", label: "参数设置", onClick: () => setPanel("settings") },
              ]}
            />
          </>
        }
      />
      {next && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={`「${next.k.code}」的版本 v${next.version} 将于 ${date(next.destroy_after)} 销毁${pending.length > 1 ? `，共 ${pending.length} 个版本待销毁` : ""}`}
          action={<Link href={`/keys/${next.k.id}`}>查看</Link>}
        />
      )}
      <ListToolbar>
        <SearchInput placeholder="搜索密钥编码、用途、应用" value={search} onChange={setSearch} />
        <Select
          allowClear
          aria-label="状态"
          placeholder="全部状态"
          style={{ width: 130 }}
          value={status}
          onChange={setStatus}
          options={[
            { value: "enabled", label: "启用" },
            { value: "disabled", label: "停用" },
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
        empty={kw || status ? "没有符合条件的密钥" : "暂无密钥"}
        columns={[
          { title: "密钥", minWidth: 220, render: (_, k) => <NameCell name={k.code} sub={k.purpose} /> },
          { title: "授权应用", minWidth: 220, render: (_, k) => <Callers codes={Object.keys(k.callers)} /> },
          { title: "主版本", width: 90, render: (_, k) => `v${k.primary_version}` },
          {
            title: "状态",
            width: 170,
            render: (_, k) => (
              <Tags>
                {k.status === "enabled" ? <Tag color="success">启用</Tag> : <Tag>停用</Tag>}
                {k.pending_destroy.length > 0 && <Tag color="error">有版本待销毁</Tag>}
              </Tags>
            ),
          },
          { title: "下次轮换", width: 130, render: (_, k) => date(k.next_rotation) },
          {
            title: "操作",
            width: 110,
            render: (_, k) => {
              const write = guard(levelOf(me, k.id), "WRITE");
              const owner = guard(levelOf(me, k.id), "OWNER");
              const enabled = k.status === "enabled";
              return (
                <RowActions
                  items={[
                    enabled
                      ? { key: "rotate", label: "轮换", primary: true, disabled: write.disabled, hint: write.title, onClick: () => actions.rotate(k) }
                      : { key: "enable", label: "启用", primary: true, disabled: owner.disabled, hint: owner.title, onClick: () => void actions.enable(k) },
                    { key: "edit", label: "编辑", disabled: write.disabled, hint: write.title, onClick: () => setPanel(k) },
                    enabled && { key: "disable", label: "停用", danger: true, disabled: owner.disabled, hint: owner.title, onClick: () => actions.disable(k) },
                  ]}
                />
              );
            },
          },
        ]}
      />
      {panel === "root" && <RootDrawer onClose={close} />}
      {panel === "settings" && <SettingsDrawer onClose={close} />}
      {panel === "new" && <KeyForm initial={null} callers={list.data?.callers ?? []} onClose={close} />}
      {panel && typeof panel === "object" && <KeyForm initial={panel} callers={[]} onClose={close} />}
    </>
  );
}
