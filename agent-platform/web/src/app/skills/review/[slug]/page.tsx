"use client";

import { usePathParams } from "@atlas/site";

import { ReviewPage } from "@/features/skills/ReviewPages";

export default function Page() {
  return <ReviewPage slug={usePathParams("/skills/review/[slug]").slug} />;
}
