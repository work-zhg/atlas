"use client";

import { Button } from "antd";

import { t } from "./i18n";
import { Rich } from "./localized";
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
      {query.isFetchNextPageError && <div role="alert"><Rich>{t.rich("common.loadFailedBecause", { error: errorText(query.error) })}</Rich></div>}
      <Button type="text" size="small" loading={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
        {t("list.loadMore")}
      </Button>
    </div>
  );
}
