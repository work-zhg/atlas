"use client";

import { api, dateTime, NO_WRITE, TENANT_MODULE, useAccess } from "@atlas/ops-ui";
import { copyText, DataTable, ErrorBox, errorText, Icon, ListToolbar, LoadMore, NameCell, PageHead, SearchInput, useDebounced } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Switch, Tag } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { SettingsDrawer } from "@/components/signup/SettingsDrawer";
import { useApps } from "@/lib/hooks";
import type { SignupRecord, SignupSettings, SignupStatus } from "@/lib/types";

const STATUS: Record<SignupStatus, { label: string; color: string }> = {
  OPENING: { label: "开通中", color: "processing" },
  READY: { label: "初始化中", color: "processing" },
  DONE: { label: "已完成", color: "success" },
  VOID: { label: "已作废", color: "default" },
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
        title="自助注册"
        extra={
          settings.data && (
            <>
              <SignupSwitch settings={settings.data} />
              <Button icon={<Icon name="sliders" size={15} />} onClick={() => setEditing(true)}>
                注册设置
              </Button>
            </>
          )
        }
      />
      <ErrorBox error={settings.error} onRetry={() => void settings.refetch()} />
      <ListToolbar>
        <SearchInput placeholder="搜索来源 IP" value={ip} onChange={setIp} />
      </ListToolbar>
      <DataTable<SignupRecord>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={q.data?.pages.flat()}
        empty={filter ? "没有符合条件的注册记录" : "暂无注册记录"}
        onOpen={(r) => {
          if (r.status !== "VOID") router.push(`/tenants/${r.tenant_id}`);
        }}
        columns={[
          { title: "企业", minWidth: 200, render: (_, r) => <NameCell name={r.tenant_name} sub={r.tenant_code} mono /> },
          { title: "管理员账号", minWidth: 160, dataIndex: "admin_account" },
          { title: "来源 IP", width: 160, render: (_, r) => <span className="ops-mono">{r.ip}</span> },
          { title: "状态", width: 110, render: (_, r) => <Tag color={STATUS[r.status].color}>{STATUS[r.status].label}</Tag> },
          { title: "注册时间", width: 180, render: (_, r) => dateTime(r.created_at) },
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
      title: on ? "开放自助注册？" : "关闭自助注册？",
      content: on ? "登录页将显示注册入口，任何人都可以注册企业。" : "登录页将隐藏注册入口，已注册的企业不受影响。",
      okText: on ? "开放" : "关闭",
      onOk: async () => {
        const { plan, limits, reserved_codes, terms_url, version } = settings;
        try {
          await api.put("/signup/settings", { enabled: on, plan, limits, reserved_codes, terms_url, version });
          message.success(on ? "已开放自助注册" : "已关闭自助注册");
        } catch (e) {
          if (e instanceof ApiError && e.code === "VERSION_CONFLICT") message.warning("注册设置已被其他人修改，请重试");
          else message.error(errorText(e));
        }
        await qc.invalidateQueries({ queryKey: ["signup-settings"] });
      },
    });
  }

  return (
    <>
      {settings.enabled && (
        <Button icon={<Icon name="copy" size={14} />} onClick={() => void copyText(url).then((ok) => (ok ? message.success("已复制") : message.error("复制失败")))}>
          复制注册链接
        </Button>
      )}
      <label className="ops-row ops-nw">
        开放注册
        <Switch aria-label="开放注册" checked={settings.enabled} disabled={!admin} title={admin ? undefined : NO_WRITE} onChange={toggle} />
      </label>
    </>
  );
}
