"use client";

import { usePathParams } from "@atlas/site";
import { ViewPage } from "@atlas/views-ui";

import { ENDPOINT } from "@/lib/api";
import { useCreateRule } from "@/lib/create";
import { useMe } from "@/lib/hooks";

export default function Page() {
  const { name } = usePathParams("/views/[name]");
  const { data: me } = useMe();
  const create = useCreateRule();
  return <ViewPage key={name} endpoint={ENDPOINT} name={name} platform={!!me?.platform} create={create} />;
}
