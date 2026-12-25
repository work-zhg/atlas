"use client";

import type { paths } from "@atlas/api-types/agent";
import { typedHttp, type ClientConfig, type TypedHttp } from "@atlas/web-core";
import { createContext, useContext, useMemo, type ReactNode } from "react";

const ClientContext = createContext<ClientConfig | null>(null);

export function AtlasClientProvider({ config, children }: { config: ClientConfig; children: ReactNode }) {
  return <ClientContext.Provider value={config}>{children}</ClientContext.Provider>;
}

export function useAtlasClient(): ClientConfig {
  const c = useContext(ClientContext);
  if (!c) throw new Error("缺少 <AtlasClientProvider>：对话组件需要知道 Atlas 接口地址");
  return c;
}

export type AtlasHttp = TypedHttp<paths>;

export function useAtlasHttp(): AtlasHttp {
  const c = useAtlasClient();
  return useMemo(() => typedHttp<paths>(c), [c]);
}
