"use client";

import { AntdRegistry } from "@ant-design/nextjs-registry";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { useState, type ReactNode } from "react";

import { atlasTheme } from "@atlas/ui";
import { requestDefaults } from "@atlas/web-core";


export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { ...requestDefaults.queries, staleTime: 10_000, refetchOnWindowFocus: false },
          mutations: requestDefaults.mutations,
        },
      }),
  );
  return (
    <AntdRegistry>
      <ConfigProvider locale={zhCN} theme={atlasTheme}>
        <AntdApp>
          <QueryClientProvider client={client}>{children}</QueryClientProvider>
        </AntdApp>
      </ConfigProvider>
    </AntdRegistry>
  );
}
