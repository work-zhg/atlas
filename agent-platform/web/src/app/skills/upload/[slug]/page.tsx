"use client";

import { usePathParams } from "@atlas/site";

import { SkillUploadPage } from "@/features/skills/UploadPage";

export default function Page() {
  return <SkillUploadPage slug={usePathParams("/skills/upload/[slug]").slug} />;
}
