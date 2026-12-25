"use client";

import { PageHead } from "@atlas/ui";
import { AppConfigPanel } from "@atlas/appconfig-ui";
import { atLeast } from "@atlas/web-core";

import { API_BASE } from "@/lib/api";
import { useMe } from "@/lib/session";

export default function SettingsPage() {
  const { data: me } = useMe();
  const owner = atLeast(me?.key_all, "OWNER");
  return (
    <>
      <PageHead
        title="系统参数"
        sub={owner ? "全平台统一的密钥策略和服务设置，不按密钥设" : "全平台统一的密钥策略和服务设置。改要「全部密钥」Owner"}
      />
      <AppConfigPanel
        endpoint={`${API_BASE}/v1/configs`}
        readOnly={!owner}
      />
    </>
  );
}
