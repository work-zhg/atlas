"use client";

import { type ServiceDescriptions, useDescription } from "@/api/descriptions";

export function useExampleQuestion(found: ServiceDescriptions | undefined): string | undefined {
  const id = found?.tools.find((one) => one.id && one.score && one.score.wrong < one.score.total)?.id ?? "";
  const { data } = useDescription(id, !!id);
  return data?.questions?.find((one) => one.should_use && one.current?.used)?.text;
}
