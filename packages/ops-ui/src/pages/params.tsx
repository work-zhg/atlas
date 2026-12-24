"use client";

/**
 * 系统参数：一个系统的应用配置库里的系统参数（不含任何租户内容；租户设置由租户管理员在各应用里改）。
 * 面板是共享组件 @atlas/appconfig-ui，接口经运营服务转到这个系统的 /ops/v1/configs。
 */
import { AppConfigPanel } from "@atlas/appconfig-ui";
import { PageHead } from "@atlas/ui";

import { opsEndpoint } from "../api";
import { useAccess } from "../session";

export function ParamsPage({ system }: { system: string }) {
  const acc = useAccess();
  return (
    <>
      <PageHead title="系统参数" sub="改了下一次用到时生效，每次修改留一个版本，可以回滚" />
      <AppConfigPanel endpoint={`${opsEndpoint(system)}/configs`} readOnly={!acc.write(acc.moduleOf(system))} />
    </>
  );
}
