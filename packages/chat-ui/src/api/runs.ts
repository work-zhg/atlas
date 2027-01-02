"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ApprovalMode } from "../lib/events";
import { useAtlasHttp } from "../client";
import type { ChatRef } from "@atlas/web-core";
import { applyEvents, initialRunState, type RunState } from "../lib/run-reducer";
import { qk } from "./keys";
import type { ApprovalDecision, RunAccepted, SettledApprovalList } from "./types";

export interface SendMessageInput {
  threadId: string;
  content: { type: string; text?: string; [k: string]: unknown }[];
  references?: ChatRef[];
  idempotencyKey?: string;
  approvalMode?: ApprovalMode;
  model?: string;
  interject?: boolean;
}

export type SubmitRun = (input: SendMessageInput) => Promise<RunAccepted>;

export function useSendMessage(submitRun?: SubmitRun) {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: (input: SendMessageInput) => {
      if (submitRun) return submitRun(input);
      const { threadId, content, references, idempotencyKey, approvalMode, model, interject } = input;
      return http.post(
        `/v1/threads/${threadId}/runs`,
        {
          content,
          ...(references?.length ? { references } : {}),
          ...(approvalMode ? { approval_mode: approvalMode } : {}),
          ...(model ? { model } : {}),
          ...(interject ? { interject } : {}),
        },
        idempotencyKey ? { headers: { "Idempotency-Key": idempotencyKey } } : undefined,
      );
    },
    onSuccess: (accepted, vars) => {
      if (accepted.status === "waiting") {
        void qc.invalidateQueries({ queryKey: qk.threads.inputs(vars.threadId) });
        return;
      }
      void qc.invalidateQueries({ queryKey: qk.threads.messages(vars.threadId) });
      void qc.invalidateQueries({ queryKey: qk.threads.all });
    },
  });
}

export function useRun(runId: string | undefined, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.runs.detail(runId ?? ""),
    queryFn: () => http.get(`/v1/runs/${runId}`),
    enabled: Boolean(runId) && enabled,
  });
}

export function useRunTrace(runId: string | undefined, enabled = true) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.runs.trace(runId ?? ""),
    queryFn: () => http.get(`/v1/runs/${runId}/trace`),
    select: (res): RunState => applyEvents(initialRunState, res.data),
    enabled: Boolean(runId) && enabled,
    staleTime: Infinity,
  });
}

export function useApprovalStillPending(runId: string | undefined, approvalId: string | undefined) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.runs.approvals(runId ?? "", approvalId ?? ""),
    queryFn: () => http.get(`/v1/runs/${runId}/approvals`),
    select: (list) => list.data.some((a) => a.id === approvalId),
    enabled: Boolean(runId && approvalId),
    staleTime: 0,
  });
}

export function useSettledApproval(runId: string | undefined, approvalId: string, enabled: boolean) {
  const http = useAtlasHttp();
  return useQuery({
    queryKey: qk.runs.decisions(runId ?? ""),
    queryFn: () => http.get(`/v1/runs/${runId}/decisions`),
    select: (list) => list.data.find((a) => a.approval_id === approvalId),
    enabled: Boolean(runId) && enabled,
    staleTime: 60_000,
  });
}

export interface DecideApprovalInput {
  runId: string;
  approvalId: string;
  decision: ApprovalDecision["decision"];
  approvalMode?: NonNullable<ApprovalDecision["approval_mode"]>;
  feedback?: string;
  answers?: NonNullable<ApprovalDecision["answers"]>;
}

export function useDecideApproval() {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: ({
      runId,
      approvalId,
      decision,
      approvalMode,
      feedback,
      answers,
    }: DecideApprovalInput) =>
      http.post(`/v1/runs/${runId}/approvals/${approvalId}`, {
        decision,
        ...(approvalMode ? { approval_mode: approvalMode } : {}),
        ...(feedback ? { feedback } : {}),
        ...(answers ? { answers } : {}),
      }),
    onSuccess: (_d, vars) => {
      void qc.invalidateQueries({ queryKey: qk.runs.detail(vars.runId) });
      void qc.invalidateQueries({ queryKey: qk.runs.approvals(vars.runId, vars.approvalId) });
      const made = { approval_id: vars.approvalId, decision: vars.decision, approval_mode: vars.approvalMode ?? null };
      qc.setQueryData<SettledApprovalList>(qk.runs.decisions(vars.runId), (known) => ({
        data: [...(known?.data ?? []).filter((one) => one.approval_id !== made.approval_id), made],
      }));
      void qc.invalidateQueries({ queryKey: qk.runs.decisions(vars.runId) });
    },
  });
}

export function useCancelRun() {
  const qc = useQueryClient();
  const http = useAtlasHttp();
  return useMutation({
    mutationFn: (runId: string) => http.post(`/v1/runs/${runId}/cancel`),
    onSuccess: (run) => {
      qc.setQueryData(qk.runs.detail(run.id), run);
    },
  });
}
