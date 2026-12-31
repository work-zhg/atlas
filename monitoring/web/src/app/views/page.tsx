"use client";

import { ViewsPage } from "@atlas/views-ui";

import { ENDPOINT } from "@/lib/api";
import { useCreateRule } from "@/lib/create";
import { useMe } from "@/lib/hooks";

export default function Page() {
  const { data: me } = useMe();
  const create = useCreateRule();
  return <ViewsPage endpoint={ENDPOINT} platform={!!me?.platform} create={create} />;
}
