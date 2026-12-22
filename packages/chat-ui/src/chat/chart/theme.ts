/**
 * ChartTheme：所有图一个样（c4-model/agent/chart/code-chart-card.html）。
 *
 * 快照里没有宽高、主题、动画：由这里统一定，以后改主题不用动历史数据。配色跟 Atlas 浅色主题
 * （@atlas/ui 的 palette）走，主色打头。
 */
import { palette } from "@atlas/ui/src/theme/antd";

/** 分类配色：主色打头，相邻两色色相拉开，10 种以内不重复 */
const CATEGORY = [
  palette.primary,
  "#0EA5E9",
  "#F59E0B",
  "#10B981",
  "#EC4899",
  "#8B5CF6",
  "#EF4444",
  "#14B8A6",
  "#F97316",
  "#64748B",
];

export const CHART_THEME = {
  type: "classic",
  color: palette.primary,
  category10: CATEGORY,
  category20: CATEGORY,
} as const;

/** 卡片里图的高度：饼图、雷达图是圆的，矮一点 */
export function chartHeight(kind: string, enlarged = false): number {
  if (enlarged) return 520;
  return kind === "Pie" || kind === "Radar" ? 280 : 320;
}
