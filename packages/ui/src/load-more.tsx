"use client";

import { Button } from "antd";

import { errorText } from "./error";
import styles from "./ui.module.css";

export interface LoadMoreProps {
  /** useInfiniteQuery 的结果（只用这几项，@atlas/ui 不依赖 react-query） */
  query: {
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    isFetchNextPageError?: boolean;
    error?: unknown;
    fetchNextPage: () => unknown;
  };
}

/** 游标分页的列表底下的「加载更多」：没有下一页就不显示，取失败说明原因、可以再点。 */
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
