"use client";

import type { AppCreate, AppSecretOut } from "@atlas/api-types/usercenter";
import { AppIcon, type AppInfo, day, NO_WRITE, uc } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { appFields } from "@/components/appForm";
import { FieldsDrawer } from "@/components/FieldsDrawer";
import { SecretModal, useAppActions } from "@/components/useAppActions";
import { useAct } from "@/lib/act";

export default function AppsPage() {
  const router = useRouter();
  const act = useAct();
  const actions = useAppActions();
  const q = useQuery({ queryKey: ["apps"], queryFn: () => uc.get("/apps") });
  const [keyword, setKeyword] = useState("");
  const [kind, setKind] = useState<"builtin" | "external">();
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<AppSecretOut | null>(null);
  const kw = keyword.trim().toLowerCase();
  const rows = q.data?.filter(
    (a) => (!kw || a.name.toLowerCase().includes(kw) || (a.code ?? "").includes(kw)) && (!kind || a.is_platform === (kind === "builtin")),
  );

  return (
    <>
      <PageHead
        title="应用管理"
        extra={
          <Button
            type="primary"
            icon={<Icon name="plus" />}
            disabled={!actions.admin}
            title={actions.admin ? undefined : NO_WRITE}
            onClick={() => setCreating(true)}
          >
            接入应用
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput placeholder="搜索应用名称、编码" value={keyword} onChange={setKeyword} />
        <Select
          allowClear
          aria-label="类型"
          placeholder="全部类型"
          style={{ width: 130 }}
          value={kind}
          onChange={setKind}
          options={[
            { value: "builtin", label: "内置" },
            { value: "external", label: "外部" },
          ]}
        />
      </ListToolbar>
      <DataTable<AppInfo>
        rowKey="id"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={rows}
        pagination={LOCAL_PAGING}
        empty={kw || kind ? "没有符合条件的应用" : "暂无应用"}
        onOpen={(a) => router.push(`/apps/${a.id}`)}
        columns={[
          {
            title: "应用",
            minWidth: 220,
            render: (_, a) => (
              <span className="ops-row">
                <AppIcon app={a} size={32} />
                <NameCell name={a.name} sub={a.code} mono />
              </span>
            ),
          },
          { title: "类型", width: 90, render: (_, a) => (a.is_platform ? "内置" : "外部") },
          { title: "入口地址", minWidth: 200, render: (_, a) => <span className="ops-mono">{a.home_url ?? "—"}</span> },
          { title: "状态", width: 100, render: (_, a) => (a.status === "active" ? <Tag color="success">正常</Tag> : <Tag>已停用</Tag>) },
          { title: "接入日期", width: 130, render: (_, a) => day(a.created_at) },
          { title: "操作", width: 100, render: (_, a) => <RowActions items={actions.items(a)} /> },
        ]}
      />
      {creating && (
        <FieldsDrawer<AppCreate>
          title="接入应用"
          okText="接入"
          fields={appFields()}
          onClose={() => setCreating(false)}
          onSubmit={(v) => act(async () => setCreated(await uc.post("/apps", v)), "已接入", [["apps"]])}
        />
      )}
      {created && (
        <SecretModal
          rows={[
            ["App Key", created.app.app_key ?? ""],
            ["App Secret", created.app_secret],
          ]}
          onClose={() => setCreated(null)}
        />
      )}
      {actions.element}
    </>
  );
}
