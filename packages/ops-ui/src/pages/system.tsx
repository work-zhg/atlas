"use client";

import type { Capability } from "@atlas/api-types/opscenter";
import { AppConfigPanel } from "@atlas/appconfig-ui";
import { JobsPanel } from "@atlas/jobs-ui";
import { PageHead } from "@atlas/ui";
import { Select, Spin } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, type ReactNode } from "react";

import { t } from "../i18n";
import { opsEndpoint } from "../api";
import { useAccess, useSystems, withCapability } from "../session";
import type { SystemInfo } from "../types";

function PickSystem({ capability, children }: { capability: Capability; children: (system: SystemInfo, picker: ReactNode) => ReactNode }) {
  const router = useRouter();
  const wanted = useSearchParams().get("system");
  const acc = useAccess();
  const { data } = useSystems();
  const systems = withCapability(data, capability).filter((s) => acc.read(s.module));
  const system = systems.find((s) => s.code === wanted) ?? systems[0];
  if (!system) return null;
  return children(
    system,
    <Select
      showSearch
      optionFilterProp="label"
      aria-label={t("nav.system")}
      style={{ width: 160 }}
      value={system.code}
      options={systems.map((s) => ({ value: s.code, label: s.name }))}
      onChange={(code: string) => router.replace(`?system=${code}`)}
    />,
  );
}

export function ParamsPage() {
  const acc = useAccess();
  return (
    <Suspense fallback={<Spin />}>
      <PageHead title={t("nav.params")} />
      <PickSystem capability="settings">
        {(s, picker) => (
          <AppConfigPanel key={s.code} lead={picker} endpoint={`${opsEndpoint(s.code)}/configs`} readOnly={!acc.has(s.module, s.settings_level)} />
        )}
      </PickSystem>
    </Suspense>
  );
}

export function JobsPage() {
  return (
    <Suspense fallback={<Spin />}>
      <PageHead title={t("nav.jobs")} />
      <PickSystem capability="jobs">
        {(s, picker) => <JobsPanel key={s.code} lead={picker} endpoint={`${opsEndpoint(s.code)}/jobs`} />}
      </PickSystem>
    </Suspense>
  );
}
