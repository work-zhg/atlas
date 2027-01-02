"use client";

import { usePathParams } from "@atlas/site";

import { DraftPage } from "@/features/mcp/DraftPage";
import { ManagerGate } from "@/features/mcp/McpGate";

export default function Page() {
  const { name } = usePathParams("/mcp/connect/[name]");
  return (
    <ManagerGate>
      <DraftPage key={name} name={name} />
    </ManagerGate>
  );
}
