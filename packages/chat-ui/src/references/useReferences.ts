import { MAX_REFS, type ChatRef } from "@atlas/web-core";
import { App } from "antd";
import { useCallback, useEffect, useState } from "react";

import { readDraft, saveDraft } from "../lib/draft";
import { sameRef } from "./source";

function keptRefs(key: string): ChatRef[] {
  try {
    return JSON.parse(readDraft(key) || "[]") as ChatRef[];
  } catch {
    return [];
  }
}

export function useReferences(draftKey: string | undefined) {
  const { message } = App.useApp();
  const [refs, setRefs] = useState<ChatRef[]>([]);
  const key = draftKey && `${draftKey}:refs`;
  useEffect(() => {
    if (key) setRefs((now) => (now.length ? now : keptRefs(key)));
  }, [key]);
  const replace = useCallback(
    (next: ChatRef[]) => {
      setRefs(next);
      saveDraft(key, next.length ? JSON.stringify(next) : "");
    },
    [key],
  );
  const add = (ref: ChatRef) => {
    if (refs.some((r) => sameRef(r, ref))) return;
    if (refs.length >= MAX_REFS) message.warning(`最多引用 ${MAX_REFS} 项，更多内容请引用整个项目`);
    else replace([...refs, ref]);
  };
  const remove = (ref: ChatRef) => replace(refs.filter((r) => r !== ref));
  return { refs, replace, add, remove };
}
