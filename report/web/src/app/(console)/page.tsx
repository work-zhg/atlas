"use client";

/** 首页：有收藏的看板就打开第一个收藏，没有就到看板列表。 */
import { ErrorBox } from "@atlas/ui";
import { Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useDashboards } from "@/lib/hooks";

export default function Home() {
  const router = useRouter();
  const { data, error, isLoadingError, refetch } = useDashboards({ view: "starred", size: 1 });
  useEffect(() => {
    if (!data) return;
    const first = data.items[0];
    router.replace(first ? `/dashboards/${first.dashboard_uuid}` : "/dashboards");
  }, [data, router]);
  if (isLoadingError) return <ErrorBox error={error} onRetry={() => void refetch()} />;
  return <Spin style={{ display: "block", marginTop: 120 }} />;
}
