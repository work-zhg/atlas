"use client";

import { usePathParams } from "@atlas/site";

import { ImprovePage } from "@/features/mcp/ImprovePage";
import { ManagerGate } from "@/features/mcp/McpGate";

export default function Page() {
  const { name } = usePathParams("/mcp/improve/[name]");
  return (
    <ManagerGate>
      <ImprovePage key={name} name={name} />
    </ManagerGate>
  );
}
