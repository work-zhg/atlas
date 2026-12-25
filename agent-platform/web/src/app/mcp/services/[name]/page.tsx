"use client";


import { usePathParams } from "@atlas/site";
import { GwGate } from "@/features/catalog/McpPage";
import { ServiceDetail } from "@/features/catalog/McpService";

export default function Page() {
  const { name } = usePathParams("/mcp/services/[name]");
  return <GwGate>{(me) => <ServiceDetail name={name} me={me} />}</GwGate>;
}
