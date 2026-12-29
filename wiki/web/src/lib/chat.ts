import { type ChatRef, chatUrl, MAX_REFS, type RefResult, sendToChat, takeFromChat } from "@atlas/web-core";
import { App } from "antd";
import { createContext, createElement, useCallback, useContext, useEffect, useState } from "react";

import { t } from "@/i18n";
import { openChat } from "./actions";

const CLOSING_MS = 300;

export const FromChat = createContext<string | null>(null);

export function useOpenedFromChat(): string | null {
  const [chat, setChat] = useState<string | null>(null);
  useEffect(() => {
    const later = setTimeout(() => setChat(takeFromChat()));
    return () => clearTimeout(later);
  }, []);
  return chat;
}

function goBack(chat: string): void {
  window.close();
  setTimeout(() => window.location.assign(chatUrl(chat)), CLOSING_MS);
}

export function useCite(): { hosted: boolean; cite: (ref: ChatRef) => Promise<void> } {
  const { message } = App.useApp();
  const chat = useContext(FromChat);
  const cite = useCallback(
    async (ref: ChatRef) => {
      if (!chat) return openChat([ref]);
      const result: RefResult = await sendToChat(chat, ref);
      if (result === "closed") window.location.assign(chatUrl(chat, ref));
      else if (result === "full") message.warning(t("chat.full", { max: MAX_REFS }));
      else message.success(createElement("span", null, `${t("chat.quoted")}　`, createElement("a", { onClick: () => goBack(chat) }, t("chat.goBack"))));
    },
    [chat, message],
  );
  return { hosted: chat !== null, cite };
}
