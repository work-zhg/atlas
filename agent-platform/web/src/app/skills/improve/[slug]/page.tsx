"use client";

import { usePathParams } from "@atlas/site";

import { ImprovePage } from "@/features/skills/ImprovePage";

export default function Page() {
  return <ImprovePage slug={usePathParams("/skills/improve/[slug]").slug} />;
}
