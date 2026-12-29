"use client";

import { api, dateTime, NO_WRITE, TENANT_MODULE, useAccess } from "@atlas/ops-ui";
import { copyText, DataTable, ErrorBox, errorText, Icon, ListToolbar, LoadMore, NameCell, PageHead, SearchInput, useDebounced } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Switch, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { SettingsDrawer } from "@/components/signup/SettingsDrawer";
import { useApps } from "@/lib/hooks";
import type { SignupRecord, SignupSettings, SignupStatus } from "@/lib/types";

const STATUS: Record<SignupStatus, { label: string; color: string }> = {
  OPENING: { label: t("signup.opening"), color: "processing" },
  READY: { label: t("signup.preparing"), color: "processing" },
  DONE: { label: t("common.completed"), color: "success" },
  VOID: { label: t("signup.void"), color: "default" },
};

const PAGE = 50;

export default function SignupPage() {
  const router = useRouter();
  const [ip, setIp] = useState("");
  const [editing, setEditing] = useState(false);
  const filter = useDebounced(ip.trim(), 300);
  const settings = useQuery({ queryKey: ["signup-settings"], queryFn: () => api.get("/signup/settings") });
  const q = useInfiniteQuery({
    queryKey: ["signup-records", filter],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => api.get("/signup/records", { ip: filter || undefined, before: pageParam, limit: PAGE }),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1]!.created_at : undefined),
  });

  return (
    <>
      <PageHead
        title={t("signup.title")}
        extra={
          settings.data && (
            <>
              <SignupSwitch settings={settings.data} />
              <Button icon={<Icon name="sliders" size={15} />} onClick={() => setEditing(true)}>
                {t("signup.settings")}
              </Button>
            </>
          )
        }
      />
      <ErrorBox error={settings.error} onRetry={() => void settings.refetch()} />
      <ListToolbar>
        <SearchInput placeholder={t("signup.search")} value={ip} onChange={setIp} />
      </ListToolbar>
      <DataTable<SignupRecord>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={q.data?.pages.flat()}
        empty={filter ? t("signup.noMatch") : t("signup.none")}
        onOpen={(r) => {
          if (r.status !== "VOID") router.push(`/tenants/${r.tenant_id}`);
        }}
        columns={[
          { title: t("common.organization"), minWidth: 200, render: (_, r) => <NameCell name={r.tenant_name} sub={r.tenant_code} mono /> },
          { title: t("signup.admin"), minWidth: 160, dataIndex: "admin_account" },
          { title: t("signup.sourceIp"), width: 160, render: (_, r) => <span className="ops-mono">{r.ip}</span> },
          { title: t("common.status"), width: 110, render: (_, r) => <Tag color={STATUS[r.status].color}>{STATUS[r.status].label}</Tag> },
          { title: t("signup.time"), width: 180, render: (_, r) => dateTime(r.created_at) },
        ]}
      />
      <LoadMore query={q} />
      {editing && settings.data && <SettingsDrawer settings={settings.data} onClose={() => setEditing(false)} />}
    </>
  );
}

function SignupSwitch({ settings }: { settings: SignupSettings }) {
  const admin = useAccess().write(TENANT_MODULE);
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const { ucOrigin } = useApps();
  const url = `${ucOrigin}/signup`;

  function toggle(on: boolean) {
    modal.confirm({
      title: on ? t("signup.confirmOpen") : t("signup.confirmClose"),
      content: on ? t("signup.openEffect") : t("signup.closeEffect"),
      okText: on ? t("signup.open") : t("common.close"),
      onOk: async () => {
        const { plan, limits, reserved_codes, terms_url, version } = settings;
        try {
          await api.put("/signup/settings", { enabled: on, plan, limits, reserved_codes, terms_url, version });
          message.success(on ? t("signup.opened") : t("signup.closed"));
        } catch (e) {
          if (e instanceof ApiError && e.code === "VERSION_CONFLICT") message.warning(t("signup.conflict"));
          else message.error(errorText(e));
        }
        await qc.invalidateQueries({ queryKey: ["signup-settings"] });
      },
    });
  }

  return (
    <>
      {settings.enabled && (
        <Button icon={<Icon name="copy" size={14} />} onClick={() => void copyText(url).then((ok) => (ok ? message.success(t("common.copied")) : message.error(t("signup.copyFailed"))))}>
          {t("signup.copyLink")}
        </Button>
      )}
      <label className="ops-row ops-nw">
        {t("signup.openSwitch")}
        <Switch aria-label={t("signup.openSwitch")} checked={settings.enabled} disabled={!admin} title={admin ? undefined : NO_WRITE} onChange={toggle} />
      </label>
    </>
  );
}
