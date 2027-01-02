"use client";

import { useCheckItems } from "@/api/skill-app";
import type { CheckItem } from "@/api/skill-types";

export function useCheckWords(): (id: string) => Pick<CheckItem, "name" | "covers" | "title" | "consequence" | "advice"> {
  const items = useCheckItems().data ?? [];
  const known = new Map(items.map((one) => [one.id, one]));
  return (id) => known.get(id) ?? { name: id, covers: "", title: id, consequence: null, advice: null };
}
