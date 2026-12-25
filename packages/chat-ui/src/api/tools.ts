"use client";

import { useQuery } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import type { StepVocab } from "../lib/steps";

export function useToolSteps(): StepVocab {
  const http = useAtlasHttp();
  const q = useQuery({
    queryKey: ["tools", "steps"],
    queryFn: async () => (await http.get("/v1/tools/steps")).steps,
    staleTime: Infinity,
  });
  return q.data ?? EMPTY;
}

const EMPTY: StepVocab = {};
