import { palette } from "@atlas/ui/src/theme/antd";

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

export function chartHeight(kind: string, enlarged = false): number {
  if (enlarged) return 520;
  return kind === "Pie" || kind === "Radar" ? 280 : 320;
}
