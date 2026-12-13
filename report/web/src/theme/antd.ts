/**
 * AntD 主题 —— 与 Atlas 同一套值（照抄 coderepo/web/src/theme/antd.ts，原因见 tokens.css 顶部）。
 *
 * ★ 颜色对比度在 Atlas 的 design-system MASTER.md §2 实测过，不要凭感觉调。
 */
import { theme, type ThemeConfig } from "antd";

/** 语义色 —— 与 tokens.css 的 CSS 变量保持一致，两边都要改。 */
export const palette = {
  bgBase: "#FFFFFF",
  bgLayout: "#F6F7F9",
  bgContainer: "#FFFFFF",
  bgElevated: "#FFFFFF",
  bgSide: "#FBFBFD",
  borderSplit: "#E6E8EE",
  borderControl: "#D5D9E2",
  text: "#0F172A",
  textSecondary: "#475569",
  textTertiary: "#64748B",
  primary: "#4F46E5",
  /** 浅底上的链接 / 焦点色 */
  primaryText: "#4338CA",
  success: "#16A34A",
  warning: "#D97706",
  error: "#DC2626",
} as const;

/** 不走 Google Fonts CDN（大陆不可达且 FOIT），用系统字体栈。 */
export const FONT_STACK =
  'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';

export const reportTheme: ThemeConfig = {
  algorithm: theme.defaultAlgorithm,
  token: {
    colorPrimary: palette.primary,
    colorInfo: palette.primary,
    colorSuccess: palette.success,
    colorWarning: palette.warning,
    colorError: palette.error,
    colorBgBase: palette.bgBase,
    colorBgLayout: palette.bgLayout,
    colorBgContainer: palette.bgContainer,
    colorBgElevated: palette.bgElevated,
    colorBorder: palette.borderControl,
    colorBorderSecondary: palette.borderSplit,
    colorText: palette.text,
    colorTextSecondary: palette.textSecondary,
    colorTextTertiary: palette.textTertiary,
    borderRadius: 8,
    controlHeight: 32,
    fontSize: 14,
    fontFamily: FONT_STACK,
    motionDurationMid: "0.18s",
  },
  components: {
    Layout: { siderBg: palette.bgSide, headerBg: palette.bgBase, bodyBg: palette.bgLayout },
    Menu: { itemSelectedBg: "#EEF0FF", itemSelectedColor: palette.primaryText },
    // 卡片与表格贴近 Atlas 原型（12px 圆角、表头浅底），同用户中心
    Card: { borderRadiusLG: 12 },
    Table: { headerBg: "#FBFBFD", headerColor: palette.textTertiary, headerSplitColor: "transparent" },
  },
};

/**
 * 图表配色：主色打头，相邻两色色相拉开。和 Atlas 对话里的图表卡片同一组颜色，只是把绿色挪到第 6 位
 * （原来绿 #10B981 和粉 #EC4899 相邻，红绿色弱分不开）。颜色跟着取值走：同一个取值在所有图里同一个颜色。
 */
export const CATEGORY = [
  palette.primary,
  "#0EA5E9",
  "#F59E0B",
  "#EC4899",
  "#8B5CF6",
  "#10B981",
  "#EF4444",
  "#14B8A6",
  "#F97316",
  "#64748B",
];
