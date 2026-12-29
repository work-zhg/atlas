"use client";

import { Icon, errorText } from "@atlas/ui";
import { chooseLocale, locale, makeHttp, UC_API_BASE, webClient } from "@atlas/web-core";
import { useQuery } from "@tanstack/react-query";
import { App, Select } from "antd";
import type { CSSProperties } from "react";

import { t } from "./i18n";

export interface LocaleOption {
  code: string;
  name: string;
}

const uc = makeHttp(webClient(`${UC_API_BASE}/api/v1`));

export function useLocales(): LocaleOption[] {
  const { data } = useQuery({
    queryKey: ["shell", "locales"],
    queryFn: () => uc.get<{ locales: LocaleOption[] }>("/auth/locales"),
    staleTime: Infinity,
  });
  return data && data.locales.length > 1 ? data.locales : [];
}

export function useLanguageMenu() {
  const locales = useLocales();
  const { message } = App.useApp();
  if (!locales.length) return [];
  const choose = (code: string) =>
    uc.patch("/me", { locale: code }).then(
      () => window.location.reload(),
      (error: unknown) => void message.error(errorText(error)),
    );
  return [
    {
      key: "language",
      icon: <Icon name="globe" size={14} />,
      label: t("language.menu"),
      children: locales.map(({ code, name }) => ({
        key: `language:${code}`,
        label: name,
        icon: <Icon name="check" size={14} style={{ visibility: code === locale() ? "visible" : "hidden" }} />,
        onClick: () => void (code === locale() ? undefined : choose(code)),
      })),
    },
  ];
}

export function LanguageSelect({ className, style }: { className?: string; style?: CSSProperties }) {
  const locales = useLocales();
  if (!locales.length) return null;
  return (
    <Select
      className={className}
      style={style}
      variant="borderless"
      aria-label={t("language.menu")}
      value={locale()}
      options={locales.map(({ code, name }) => ({ value: code, label: name }))}
      onChange={chooseLocale}
    />
  );
}
