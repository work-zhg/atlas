"use client";

import { Button } from "antd";

import { errorText } from "./error";
import styles from "./ui.module.css";

export interface LoadMoreProps {
  query: {
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    isFetchNextPageError?: boolean;
    error?: unknown;
    fetchNextPage: () => unknown;
  };
}

export function LoadMore({ query }: LoadMoreProps) {
  if (!query.hasNextPage) return null;
  return (
    <div className={styles.more}>
      {query.isFetchNextPageError && <div role="alert">没有取到：{errorText(query.error)}</div>}
      <Button type="text" size="small" loading={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
        加载更多
      </Button>
    </div>
  );
}
