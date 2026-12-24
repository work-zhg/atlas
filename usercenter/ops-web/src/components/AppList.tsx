"use client";

/** 左侧直接列出全部应用，看几个应用时不用来回返回目录 */
import { AppIcon, type AppInfo, SideList, sys, UC } from "@atlas/ops-ui";
import { useQuery } from "@tanstack/react-query";

export function AppList() {
  const { data = [] } = useQuery({ queryKey: ["apps"], queryFn: () => sys(UC).get<AppInfo[]>("/apps") });
  return (
    <SideList
      head="已接入的应用"
      items={data.map((a) => ({
        key: a.id,
        href: `/apps/${a.id}`,
        icon: <AppIcon app={a} size={22} />,
        name: a.name,
        tag: a.status === "disabled" ? { text: "停用", tone: "plain" } : undefined,
      }))}
    />
  );
}
