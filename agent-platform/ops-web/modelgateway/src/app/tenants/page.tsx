"use client";

import { useAccess, useTenants, useTenantsById } from "@atlas/ops-ui";
import { ErrorBox, ListToolbar, PageHead, useDebounced } from "@atlas/ui";
import { Empty, Select } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { TenantMarket } from "@/components/market";
import { app } from "@/ops";

export default function Page() {
  return (
    <Suspense>
      <TenantModels />
    </Suspense>
  );
}

function TenantModels() {
  const acc = useAccess();
  const router = useRouter();
  const tenant = useSearchParams().get("tenant");
  const [text, setText] = useState("");
  const q = useDebounced(text, 300);
  const found = useTenants({ q, state: "all", limit: 50 });
  const current = useTenantsById(tenant ? [tenant] : []).data?.get(tenant ?? "");
  const options = (found.data?.data ?? []).filter((t) => t.status !== "closed" && t.id !== tenant);
  return (
    <>
      <PageHead title="企业添加的模型" sub="企业从模型市场添加的模型。企业自己登记的模型在企业里管，这里看不到" />
      <ErrorBox error={found.error} />
      <ListToolbar>
        <Select
          showSearch
          filterOption={false}
          style={{ width: 320 }}
          placeholder="选一个企业：输入名称或企业代码"
          value={tenant}
          loading={found.isFetching}
          onSearch={setText}
          onChange={(id) => router.replace(`/tenants?tenant=${id}`, { scroll: false })}
          options={[...(tenant ? [current ?? { id: tenant, name: tenant, code: "" }] : []), ...options].map((t) => ({ value: t.id, label: `${t.name} ${t.code}` }))}
        />
      </ListToolbar>
      {tenant ? (
        <TenantMarket key={tenant} system={app.system} tenantId={tenant} admin={acc.write(acc.moduleOf(app.system))} />
      ) : (
        <Empty description="先选一个企业" />
      )}
    </>
  );
}
