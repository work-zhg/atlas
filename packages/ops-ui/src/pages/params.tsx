"use client";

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
