"use client";

import { AntdRegistry } from "@ant-design/nextjs-registry";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp } from "antd";
import { useState, type ReactNode } from "react";

import { AtlasClientProvider } from "@atlas/chat-ui/src/client";
import { t } from "@/i18n";
import { atlasClient } from "@/lib/http";
import { LocalizedConfig } from "@atlas/ui";
import { requestDefaults } from "@atlas/web-core";

function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { ...requestDefaults.queries, staleTime: 30_000, refetchOnWindowFocus: false },
      mutations: requestDefaults.mutations,
    },
  });
}

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(makeQueryClient);

  return (
    <AntdRegistry>
      <LocalizedConfig title={t("app.title")} componentSize="middle" button={{ autoInsertSpace: false }}>
        <QueryClientProvider client={queryClient}>
          <AtlasClientProvider config={atlasClient}>
            <AntdApp>{children}</AntdApp>
          </AtlasClientProvider>
        </QueryClientProvider>
      </LocalizedConfig>
    </AntdRegistry>
  );
}
