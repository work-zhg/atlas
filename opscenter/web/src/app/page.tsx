"use client";

/** 首页：去第一个有权限的菜单（每个人能看的模块不一样） */
import { useAccess } from "@atlas/ops-ui";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { visibleGroups } from "@/lib/nav";

export default function Home() {
  const router = useRouter();
  const home = visibleGroups(useAccess())[0]!.items[0]!.href;
  useEffect(() => router.replace(home), [router, home]);
  return null;
}
