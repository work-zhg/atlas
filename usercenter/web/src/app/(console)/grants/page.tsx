"use client";

import { Spin } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";

const TAB_TARGET: Record<string, string> = { data: "/perm/data", pos: "/perm/positions", role: "/perm/grants" };

function Redirect() {
  const router = useRouter();
  const params = useSearchParams();
  useEffect(() => {
    const subject = params.get("subject");
    const target = subject ? `/perm/grants?subject=${encodeURIComponent(subject)}` : (TAB_TARGET[params.get("tab") ?? ""] ?? "/perm/grants");
    router.replace(target);
  }, [params, router]);
  return <Spin style={{ display: "block", marginTop: 120 }} />;
}

export default function OldGrantsPage() {
  return (
    <Suspense>
      <Redirect />
    </Suspense>
  );
}
