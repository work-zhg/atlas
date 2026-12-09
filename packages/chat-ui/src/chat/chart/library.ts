/**
 * ChartLibrary：图表库按需加载（c4-model/agent/chart/code-chart-card.html）。
 *
 * ★ @ant-design/plots（ant-design-charts 的统计图部分，底层 G2）体积大、大部分对话用不到：第一次出现
 *   图表时才 import()，单独一个包，对话页首屏不带它。之后复用同一个 Promise；失败了允许重试一次加载。
 * ★ 装的是 @ant-design/plots 而不是 @ant-design/charts：后者还带着关系图（G6），第一期用不上，
 *   按需加载时会被一起拉下来。两者统计图的配置写法相同。
 */
import type { ComponentType } from "react";

/** 组件名 → 组件。配置由后端检查过，这里按任意属性接 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- 每种图的配置类型不同，快照里是检查过的 JSON
export type ChartComponents = Record<string, ComponentType<any>>;

let loading: Promise<ChartComponents> | null = null;

export function loadCharts(): Promise<ChartComponents> {
  if (!loading) {
    loading = import("@ant-design/plots").then((mod) => mod as unknown as ChartComponents);
    // 加载失败不缓存：下一次（点「重试」）重新下载
    loading.catch(() => {
      loading = null;
    });
  }
  return loading;
}
