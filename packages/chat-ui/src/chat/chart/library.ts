import type { ComponentType } from "react";

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 每种图的配置类型不同，快照里是检查过的 JSON
export type ChartComponents = Record<string, ComponentType<any>>;

let loading: Promise<ChartComponents> | null = null;

export function loadCharts(): Promise<ChartComponents> {
  if (!loading) {
    loading = import("@ant-design/plots").then((mod) => mod as unknown as ChartComponents);
    loading.catch(() => {
      loading = null;
    });
  }
  return loading;
}
