"use client";

/**
 * 系统参数：轮换周期、销毁等待天数、审计保留期、明文上限、用户中心的地址……（KMS 的应用配置，
 * kms/services/kms/src/atlas_kms/params.py）。改了几秒内生效，标「重启生效」的要等滚动重启；每次修改
 * 留一个版本，可以回滚。
 *
 * ★ 是安全策略，归 KMS 管理员：「全部密钥」只读能看，Owner 能改（接口 /v1/configs 再判一次）。
 */
import { AppConfigPanel } from "@atlas/appconfig-ui";

import { PageHead } from "@/components/common";
import { API_BASE, refreshSession, writeHeaders } from "@/lib/api";
import { atLeast, useMe } from "@/lib/session";

export default function SettingsPage() {
  const { data: me } = useMe();
  const owner = atLeast(me?.key_all ?? "NONE", "OWNER");
  return (
    <>
      <PageHead
        title="系统参数"
        sub={owner ? "全平台统一的密钥策略和服务设置，不按密钥设" : "全平台统一的密钥策略和服务设置。改要「全部密钥」Owner"}
      />
      <AppConfigPanel
        endpoint={`${API_BASE}/v1/configs`}
        headers={writeHeaders}
        refresh={refreshSession}
        readOnly={!owner}
      />
    </>
  );
}
