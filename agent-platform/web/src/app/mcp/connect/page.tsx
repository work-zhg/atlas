"use client";

import { ConnectPage } from "@/features/mcp/ConnectPage";
import { ManagerGate } from "@/features/mcp/McpGate";

export default function Page() {
  return (
    <ManagerGate>
      <ConnectPage />
    </ManagerGate>
  );
}
