"use client";

import { createContext, useContext } from "react";

export const ConversationReadOnly = createContext(false);

export function useConversationReadOnly(): boolean {
  return useContext(ConversationReadOnly);
}
