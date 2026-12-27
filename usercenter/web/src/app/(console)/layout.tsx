"use client";

import { Spin } from "antd";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { ApiError } from "@atlas/web-core";

import { BackendDown, isAuthRedirect } from "@/components/BackendDown";
import { AppShell } from "@/components/shell/AppShell";
import { NoAccess } from "@/components/NoAccess";
import { accessOf, allowed } from "@/components/shell/nav";
import { useMe, withHere } from "@/lib/session";

export default function ConsoleLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { data: me, error, refetch, isFetching } = useMe();
  const ok = !!me && allowed(pathname, accessOf(me));

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) router.replace(withHere("/login"));
    else if (error instanceof ApiError && error.code === "PASSWORD_CHANGE_REQUIRED") router.replace(withHere("/change-password"));
    else if (me?.must_change_password) router.replace(withHere("/change-password"));
  }, [me, error, router]);

  if (!me && error && !isAuthRedirect(error))
    return <BackendDown error={error} onRetry={() => void refetch()} retrying={isFetching} />;
  if (!me || me.must_change_password) return <Spin style={{ display: "block", marginTop: 120 }} />;

  return (
    <AppShell me={me}>
      <div className="uc-page">{ok ? children : <NoAccess me={me} pathname={pathname} />}</div>
    </AppShell>
  );
}
