"use client";

import { AntdRegistry } from "@ant-design/nextjs-registry";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp } from "antd";
import { useState, type ReactNode } from "react";

import { LocalizedConfig } from "@atlas/ui";
import { requestDefaults } from "@atlas/web-core";

import { t } from "@/i18n";

import { FromChat, useOpenedFromChat } from "./chat";

export function Providers({ children }: { children: ReactNode }) {
  const chat = useOpenedFromChat();
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { ...requestDefaults.queries, staleTime: 0, refetchOnWindowFocus: true },
          mutations: requestDefaults.mutations,
        },
      }),
  );
  return (
    <AntdRegistry>
      <LocalizedConfig title={t("app.title")} button={{ autoInsertSpace: false }}>
        <QueryClientProvider client={client}>
          <AntdApp>
            <FromChat.Provider value={chat}>{children}</FromChat.Provider>
          </AntdApp>
        </QueryClientProvider>
      </LocalizedConfig>
    </AntdRegistry>
  );
}
