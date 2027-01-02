"use client";

import type { ChatRef } from "@atlas/web-core";
import { useCallback } from "react";

import { useSendMessage, type SendMessageInput, type SubmitRun } from "../api/runs";
import type { Message } from "../api/types";
import { newIdempotencyKey } from "../lib/id";
import type { SentState } from "./useSent";

export interface SayOptions {
  threadId: string;
  running: boolean;
  interject: boolean;
  sent: Pick<SentState, "onSend" | "onAccepted" | "forget">;
  submitRun?: SubmitRun;
  approvalMode?: SendMessageInput["approvalMode"];
  model?: string;
}

export type Say = (content: Message["content"], refs?: ChatRef[]) => Promise<void>;

export function useSay({ threadId, running, interject, sent, submitRun, approvalMode, model }: SayOptions): { say: Say; error: Error | null } {
  const { mutateAsync: submit, error } = useSendMessage(submitRun);
  const { onSend, onAccepted, forget } = sent;
  const waits = running && interject;
  const say = useCallback<Say>(
    async (content, refs = []) => {
      const shown = [...content, ...refs.map((ref) => ({ type: "reference", ...ref }))];
      if (!waits) onSend(shown);
      try {
        const accepted = await submit({
          threadId,
          content: content as SendMessageInput["content"],
          references: refs,
          idempotencyKey: newIdempotencyKey(),
          approvalMode,
          model,
          interject,
        });
        if (accepted.status === "waiting") {
          forget();
          return;
        }
        if (waits) onSend(shown);
        onAccepted(accepted);
      } catch (e) {
        forget();
        throw e;
      }
    },
    [threadId, submit, waits, interject, approvalMode, model, onSend, onAccepted, forget],
  );
  return { say, error };
}
