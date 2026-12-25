import { theme, type ThemeConfig } from "antd";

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
  primaryText: "#4338CA",
  success: "#16A34A",
  warning: "#D97706",
  error: "#DC2626",
} as const;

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
