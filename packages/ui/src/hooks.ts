"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import { t } from "./i18n";

const PHONE = "(max-width: 760px)";

function watchPhone(changed: () => void): () => void {
  const media = window.matchMedia(PHONE);
  media.addEventListener("change", changed);
  return () => media.removeEventListener("change", changed);
}

export function usePhone(): boolean {
  return useSyncExternalStore(
    watchPhone,
    () => window.matchMedia(PHONE).matches,
    () => false,
  );
}

export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

export const PAGE_SIZE = 20;

export function usePaging(filter = "") {
  const [at, setAt] = useState({ filter, page: 1 });
  const page = at.filter === filter ? at.page : 1;
  return {
    page,
    pagination: (total: number | undefined) => ({
      current: page,
      pageSize: PAGE_SIZE,
      total,
      onChange: (p: number) => setAt({ filter, page: p }),
      showSizeChanger: false,
      showTotal: (n: number) => t("list.total", { count: n }),
      hideOnSinglePage: true,
    }),
    openEnded: (hasMore: boolean | undefined, pageSize = PAGE_SIZE) => ({
      current: page,
      pageSize,
      total: page * pageSize + (hasMore ? 1 : 0),
      onChange: (p: number) => setAt({ filter, page: p }),
      showSizeChanger: false,
      hideOnSinglePage: true,
    }),
  };
}

export const LOCAL_PAGING = {
  pageSize: PAGE_SIZE,
  showSizeChanger: false,
  showTotal: (n: number) => t("list.total", { count: n }),
  hideOnSinglePage: true,
};
