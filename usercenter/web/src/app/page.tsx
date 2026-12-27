"use client";

import { Spin } from "antd";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { ApiError } from "@atlas/web-core";

import { BackendDown, isAuthRedirect } from "@/components/BackendDown";
import { landingPath } from "@/components/shell/nav";
import { useMe, withNext } from "@/lib/session";

export default function Index() {
  const router = useRouter();
  const { data, error, refetch, isFetching } = useMe();
  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) router.replace(withNext("/login"));
    else if (data?.must_change_password) router.replace(withNext("/change-password"));
    else if (data) router.replace(landingPath(data));
  }, [data, error, router]);
  if (error && !isAuthRedirect(error)) return <BackendDown error={error} onRetry={() => void refetch()} retrying={isFetching} />;
  return <Spin style={{ display: "block", marginTop: 120 }} />;
}
