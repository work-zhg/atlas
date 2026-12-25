"use client";

import { AntdRegistry } from "@ant-design/nextjs-registry";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntdApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import { useState, type ReactNode } from "react";

import { atlasTheme } from "@atlas/ui";
import { retryServerError } from "@atlas/web-core";

// 日期面板里的月份、星期跟着 dayjs 的语言，不跟 ConfigProvider 的
dayjs.locale("zh-cn");

export function Providers({ children }: { children: ReactNode }) {
  // useState 而非模块级单例：模块级会在 SSR 时被多个请求共享
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            // ★ 取数结果后端缓存 5 分钟，前端不再多缓存；切回来就重新取
            staleTime: 0,
            retry: retryServerError,
            refetchOnWindowFocus: false,
          },
          mutations: { retry: false },
        },
      }),
  );
  return (
    <AntdRegistry>
      <ConfigProvider locale={zhCN} theme={atlasTheme} button={{ autoInsertSpace: false }}>
        <AntdApp>
          <QueryClientProvider client={client}>{children}</QueryClientProvider>
        </AntdApp>
      </ConfigProvider>
    </AntdRegistry>
  );
}
