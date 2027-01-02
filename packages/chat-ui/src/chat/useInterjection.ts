"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { useChangeInput, useInputs, useWithdrawInput } from "../api/inputs";
import type { PendingInput } from "../api/types";
import { t } from "../i18n";
import { withText } from "../lib/conversation";
import type { RunState } from "../lib/run-reducer";

const NONE: PendingInput[] = [];

export interface InterjectionOptions {
  threadId: string;
  enabled: boolean;
  running: boolean;
  delivered: RunState["inputs"];
  cancel: () => Promise<unknown>;
  send: (content: PendingInput["content"]) => Promise<void>;
  putBack: (content: PendingInput["content"]) => void;
}

export interface Interjection {
  waiting: PendingInput[];
  returned: PendingInput[];
  sendingNow: string | undefined;
  error: Error | undefined;
  clearError: () => void;
  change: (input: PendingInput, text: string) => Promise<void>;
  withdraw: (input: PendingInput) => Promise<void>;
  takeBack: (input: PendingInput) => Promise<void>;
  sendNow: (input: PendingInput) => Promise<void>;
  resend: (input: PendingInput) => Promise<void>;
}

export function useInterjection({ threadId, enabled, running, delivered, cancel, send, putBack }: InterjectionOptions): Interjection {
  const listed = useInputs(threadId, enabled);
  const { mutateAsync: patch } = useChangeInput(threadId);
  const { mutateAsync: remove } = useWithdrawInput(threadId);
  const { refetch } = listed;
  const [error, setError] = useState<Error>();
  const [stopping, setStopping] = useState<PendingInput>();
  useEffect(() => {
    setError(undefined);
    setStopping(undefined);
  }, [threadId]);

  const left = useMemo(() => (listed.data ?? NONE).filter((one) => !delivered[one.id]), [listed.data, delivered]);

  const attempt = useCallback(async (work: () => Promise<unknown>): Promise<boolean> => {
    setError(undefined);
    try {
      await work();
      return true;
    } catch (e) {
      setError(e as Error);
      return false;
    }
  }, []);

  const change = useCallback(
    async (input: PendingInput, text: string) => {
      const content = withText(input.content, text);
      if (!(await attempt(() => patch({ id: input.id, content })))) putBack(content);
    },
    [attempt, patch, putBack],
  );
  const withdraw = useCallback(
    async (input: PendingInput) => {
      await attempt(() => remove(input.id));
    },
    [attempt, remove],
  );
  const takeBack = useCallback(
    async (input: PendingInput) => {
      if (await attempt(() => remove(input.id))) putBack(input.content);
    },
    [attempt, remove, putBack],
  );

  const resend = useCallback(
    async (input: PendingInput) => {
      if ((await attempt(() => remove(input.id))) && !(await attempt(() => send(input.content)))) putBack(input.content);
    },
    [attempt, remove, send, putBack],
  );

  const sendNow = useCallback(
    async (input: PendingInput) => {
      setError(undefined);
      const { data } = await refetch();
      if (!data?.some((one) => one.id === input.id && one.status === "waiting")) {
        setError(new Error(t("input.taken")));
        return;
      }
      setStopping(input);
      if (!(await attempt(cancel))) setStopping(undefined);
    },
    [attempt, cancel, refetch],
  );

  useEffect(() => {
    if (!stopping || running) return;
    setStopping(undefined);
    void resend(stopping);
  }, [stopping, running, resend]);

  return {
    waiting: left.filter((one) => one.status === "waiting"),
    returned: left.filter((one) => one.status === "returned" && one.id !== stopping?.id),
    sendingNow: stopping?.id,
    error,
    clearError: useCallback(() => setError(undefined), []),
    change,
    withdraw,
    takeBack,
    sendNow,
    resend,
  };
}
