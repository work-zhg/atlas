"use client";

import { usePathParams } from "@atlas/site";

import { ServicePage } from "@/features/mcp/ServicePage";

export default function Page() {
  const { name } = usePathParams("/mcp/services/[name]");
  return <ServicePage key={name} name={name} />;
}
