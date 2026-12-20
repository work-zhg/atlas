"use client";

/** 对话里把平台工具的调用说成人话：GET /v1/tools/steps（engine 工具注册表里的唯一一份）。 */
import { useQuery } from "@tanstack/react-query";

import { useAtlasHttp } from "../client";
import type { StepVocab } from "../lib/steps";

export function useToolSteps(): StepVocab {
  const http = useAtlasHttp();
  const q = useQuery({
    queryKey: ["tools", "steps"],
    queryFn: async () => (await http.get<{ steps: StepVocab }>("/v1/tools/steps")).steps,
    // 随平台版本变：一次会话里不会变
    staleTime: Infinity,
  });
  return q.data ?? EMPTY;
}

const EMPTY: StepVocab = {};
