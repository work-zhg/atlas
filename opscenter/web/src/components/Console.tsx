"use client";

import { access, Frame, type Me, OperatorGate, OPSCENTER, SideList, type SystemInfo, useTenantsInProgress } from "@atlas/ops-ui";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { TenantIcon } from "@/components/tenant";
import { groupOf, visibleGroups } from "@/lib/nav";

export function Console({ children }: { children: ReactNode }) {
  return (
    <OperatorGate>
      {(me, systems) => (
        <Shell me={me} systems={systems}>
          {children}
        </Shell>
      )}
    </OperatorGate>
  );
}

function Shell({ me, systems, children }: { me: Me; systems: SystemInfo[]; children: ReactNode }) {
  const groups = visibleGroups(access(me, systems));
  const current = groupOf(groups, usePathname());
  return (
    <Frame
      me={me}
      system={OPSCENTER}
      title="运营中心"
      groups={groups.map((g) => ({ label: g.label, icon: g.icon, href: g.items[0]!.href, current: g === current }))}
      items={current.items}
      side={current.items.some((i) => i.href === "/tenants") && <RunningList />}
    >
      {children}
    </Frame>
  );
}

function RunningList() {
  const { data: running = [] } = useTenantsInProgress();
  return (
    <SideList
      head="进行中的操作"
      items={running.map((t) => ({
        key: t.id,
        href: `/tenants/${t.id}`,
        icon: <TenantIcon tenant={t} size={22} />,
        name: t.name,
        tag: t.operation!.stuck ? { text: "失败重试中", tone: "danger" } : { text: "进行中", tone: "primary" },
      }))}
    />
  );
}
