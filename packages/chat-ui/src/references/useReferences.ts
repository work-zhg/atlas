import { listenForRefs, MAX_REFS, readChatDraft, type ChatDraft, type ChatRef } from "@atlas/web-core";
import { App } from "antd";
import { useCallback, useEffect, useRef, useState } from "react";

import { t } from "../i18n";
import { readDraft, saveDraft } from "../lib/draft";
import { withRef } from "./refs";

function keptRefs(key: string): ChatRef[] {
  try {
    return JSON.parse(readDraft(key) || "[]") as ChatRef[];
  } catch {
    return [];
  }
}

export interface References {
  refs: ChatRef[];
  add: (ref: ChatRef) => boolean;
  remove: (ref: ChatRef) => void;
  replace: (refs: ChatRef[]) => void;
}

export function useReferences(draftKey: string | undefined): References {
  const { message } = App.useApp();
  const [refs, setRefs] = useState<ChatRef[]>([]);
  const now = useRef<ChatRef[]>([]);
  const key = draftKey && `${draftKey}:refs`;
  const replace = useCallback(
    (next: ChatRef[]) => {
      now.current = next;
      setRefs(next);
      saveDraft(key, next.length ? JSON.stringify(next) : "");
    },
    [key],
  );
  useEffect(() => {
    if (key) replace(now.current.length ? now.current : keptRefs(key));
  }, [key, replace]);
  const add = useCallback(
    (ref: ChatRef) => {
      const next = withRef(now.current, ref);
      if (next.length > MAX_REFS) {
        message.warning(t("reference.limit", { max: MAX_REFS }));
        return false;
      }
      if (next !== now.current) replace(next);
      return true;
    },
    [message, replace],
  );
  const remove = useCallback((ref: ChatRef) => replace(now.current.filter((r) => r !== ref)), [replace]);
  return { refs, add, remove, replace };
}

export function useRefsFromPages(chat: string | null, add: References["add"]): void {
  useEffect(() => (chat ? listenForRefs(chat, add) : undefined), [chat, add]);
}

export function useBroughtDraft(onDraft: (draft: ChatDraft) => void): void {
  const take = useRef(onDraft);
  take.current = onDraft;
  useEffect(() => {
    const brought = readChatDraft(window.location.hash);
    if (!brought) return;
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
    take.current(brought);
  }, []);
}
