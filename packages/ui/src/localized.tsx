"use client";

import { isChinese } from "@atlas/web-core";
import { ConfigProvider, type ConfigProviderProps } from "antd";
import enUS from "antd/locale/en_US";
import zhCN from "antd/locale/zh_CN";
import dayjs from "dayjs";
import "dayjs/locale/zh-cn";
import { createElement, Fragment, type ReactNode, useEffect, useSyncExternalStore } from "react";

import { atlasTheme } from "./theme/antd";

dayjs.locale(isChinese() ? "zh-cn" : "en");

const never = () => () => {};

export interface LocalizedConfigProps extends Omit<ConfigProviderProps, "locale" | "theme"> {
  title?: string;
}

export function useLocalizedTitle(title: string | undefined): void {
  useEffect(() => {
    if (title && !isChinese()) document.title = title;
  }, [title]);
}

export function LocalizedConfig({ title, children, ...config }: LocalizedConfigProps) {
  const known = useSyncExternalStore(never, () => true, () => false);
  useLocalizedTitle(title);
  if (!known) return null;
  return (
    <ConfigProvider {...config} theme={atlasTheme} locale={isChinese() ? zhCN : enUS}>
      {children}
    </ConfigProvider>
  );
}

export function Rich({ children }: { children: ReactNode }) {
  return createElement(Fragment, null, ...(Array.isArray(children) ? children : [children]));
}
