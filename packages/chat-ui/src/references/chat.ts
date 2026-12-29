import { withChat } from "@atlas/web-core";
import { createContext, useContext } from "react";

import { localPage } from "./source";

export const ChatContext = createContext<string | null>(null);

export interface PageLink {
  href: string | undefined;
  target: "_blank";
  rel: string;
}

export function usePageLink(): (href: string | undefined) => PageLink {
  const chat = useContext(ChatContext);
  return (href) => {
    const page = chat && href ? localPage(href) : null;
    return page && chat ? { href: withChat(page, chat), target: "_blank", rel: "opener" } : { href, target: "_blank", rel: "noopener noreferrer" };
  };
}
