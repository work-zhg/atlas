"use client";

import type { AppCreate, AppSecretOut } from "@atlas/api-types/usercenter";
import { AppIcon, type AppInfo, day, NO_WRITE, uc } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, LOCAL_PAGING, NameCell, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Button, Select, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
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
        title={t("app.title")}
        extra={
          <Button
            type="primary"
            icon={<Icon name="plus" />}
            disabled={!actions.admin}
            title={actions.admin ? undefined : NO_WRITE}
            onClick={() => setCreating(true)}
          >
            {t("app.connect")}
          </Button>
        }
      />
      <ListToolbar>
        <SearchInput placeholder={t("app.search")} value={keyword} onChange={setKeyword} />
        <Select
          allowClear
          aria-label={t("common.type")}
          placeholder={t("common.allTypes")}
          style={{ width: 130 }}
          value={kind}
          onChange={setKind}
          options={[
            { value: "builtin", label: t("common.builtIn") },
            { value: "external", label: t("app.external") },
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
        empty={kw || kind ? t("app.noMatch") : t("app.none")}
        onOpen={(a) => router.push(`/apps/${a.id}`)}
        columns={[
          {
            title: t("common.app"),
            minWidth: 220,
            render: (_, a) => (
              <span className="ops-row">
                <AppIcon app={a} size={32} />
                <NameCell name={a.name} sub={a.code} mono />
              </span>
            ),
          },
          { title: t("common.type"), width: 90, render: (_, a) => (a.is_platform ? t("common.builtIn") : t("app.external")) },
          { title: t("app.homeUrl"), minWidth: 200, render: (_, a) => <span className="ops-mono">{a.home_url ?? "—"}</span> },
          { title: t("common.status"), width: 100, render: (_, a) => (a.status === "active" ? <Tag color="success">{t("common.normal")}</Tag> : <Tag>{t("common.disabled")}</Tag>) },
          { title: t("app.connectedOn"), width: 130, render: (_, a) => day(a.created_at) },
          { title: t("common.actions"), width: 100, render: (_, a) => <RowActions items={actions.items(a)} /> },
        ]}
      />
      {creating && (
        <FieldsDrawer<AppCreate>
          title={t("app.connect")}
          okText={t("app.connectOk")}
          fields={appFields()}
          onClose={() => setCreating(false)}
          onSubmit={(v) => act(async () => setCreated(await uc.post("/apps", v)), t("app.connected"), [["apps"]])}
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
