"use client";

import { AntdRegistry } from "@ant-design/nextjs-registry";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import { useState, type ReactNode } from "react";

import { atlasTheme } from "@atlas/ui";
import { requestDefaults } from "@atlas/web-core";

import { FromChat, useOpenedFromChat } from "./chat";

dayjs.locale("zh-cn");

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
      <ConfigProvider locale={zhCN} theme={atlasTheme} button={{ autoInsertSpace: false }}>
        <QueryClientProvider client={client}>
          <AntdApp>
            <FromChat.Provider value={chat}>{children}</FromChat.Provider>
          </AntdApp>
        </QueryClientProvider>
      </ConfigProvider>
    </AntdRegistry>
  );
}
