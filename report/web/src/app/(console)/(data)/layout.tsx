"use client";

/** 数据集这一区的左侧：数据集、分析库（分析库只有报表管理员看得到）。 */
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { Icon } from "@/components/Icon";
import { useMe } from "@/lib/hooks";

export default function DataLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { data: me } = useMe();
  const items = [
    { href: "/datasets", label: "数据集", icon: "table" as const },
    ...(me?.manager ? [{ href: "/connections", label: "分析库", icon: "db" as const }] : []),
  ];
  return (
    <>
      <aside className="rp-side" style={{ width: 200 }} aria-label="数据">
        <nav className="rp-side-list">
          {items.map((i) => (
            <Link key={i.href} href={i.href} className="rp-side-item" aria-current={pathname.startsWith(i.href) ? "page" : undefined}>
              <Icon name={i.icon} size={15} />
              <span className="n">{i.label}</span>
            </Link>
          ))}
        </nav>
      </aside>
      <main className="rp-main">{children}</main>
    </>
  );
}
