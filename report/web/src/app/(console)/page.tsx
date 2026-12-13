"use client";

/** 进来先看看板：有收藏的打开第一个收藏，没有就打开第一个；一个都没有显示空白引导。 */
import { Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useDashboards } from "@/lib/hooks";

export default function Home() {
  const router = useRouter();
  const { data } = useDashboards();
  useEffect(() => {
    if (!data) return;
    const first = data.find((d) => d.starred) ?? data[0];
    router.replace(first ? `/dashboards/${first.dashboard_uuid}` : "/dashboards");
  }, [data, router]);
  return <Spin style={{ display: "block", marginTop: 120 }} />;
}
