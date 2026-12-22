/**
 * AntD 主题：七个前端只有这一份，不要再在应用里拷一份改。
 *
 * ★ 颜色的对比度是实测过的（tokens.css 里标了比值），不要凭感觉调：绿色 #22C55E 作主色时白字
 *   只有 1.8:1，indigo #4F46E5 是 6.29:1。改色前先算对比度。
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

export const atlasTheme: ThemeConfig = {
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
    Card: { borderRadiusLG: 12 },
    // 表头：浅底、灰色细字、没有竖线；左右留白够大，贴着外框也不挤
    Table: {
      cellPaddingInlineMD: 16,
      cellPaddingInlineSM: 12,
      headerBg: palette.bgSide,
      headerColor: palette.textTertiary,
      headerSplitColor: "transparent",
      rowHoverBg: "#F9FAFC",
    },
  },
};
