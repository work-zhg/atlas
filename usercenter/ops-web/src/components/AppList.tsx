"use client";

import { AppIcon, SideList, uc } from "@atlas/ops-ui";
import { useQuery } from "@tanstack/react-query";

export function AppList() {
  const { data = [] } = useQuery({ queryKey: ["apps"], queryFn: () => uc.get("/apps") });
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
