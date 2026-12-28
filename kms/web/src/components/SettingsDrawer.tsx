"use client";

import { AppConfigPanel } from "@atlas/appconfig-ui";
import { atLeast } from "@atlas/web-core";
import { Drawer } from "antd";

import { API_BASE } from "@/lib/api";
import { useMe } from "@/lib/session";

export function SettingsDrawer({ onClose }: { onClose: () => void }) {
  const { data: me } = useMe();
  return (
    <Drawer open width={1080} title="参数设置" onClose={onClose}>
      <AppConfigPanel endpoint={`${API_BASE}/v1/configs`} readOnly={!atLeast(me?.key_all, "OWNER")} />
    </Drawer>
  );
}
