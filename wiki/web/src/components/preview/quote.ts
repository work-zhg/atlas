import { type RefObject, useEffect } from "react";

export interface Quote {
  text: string;
  x: number;
  y: number;
}

export function useTextQuote(ref: RefObject<HTMLElement | null>, onQuote: (quote: Quote | null) => void): void {
  useEffect(() => {
    const read = () => {
      const chosen = window.getSelection();
      const inside = chosen?.anchorNode && chosen.focusNode && ref.current?.contains(chosen.anchorNode) && ref.current.contains(chosen.focusNode);
      const text = inside ? chosen.toString().trim() : "";
      if (!text || !chosen) return;
      const { left, top, width } = chosen.getRangeAt(0).getBoundingClientRect();
      onQuote({ text, x: left + width / 2, y: top });
    };
    const settle = () => setTimeout(read);
    const clear = () => {
      if (window.getSelection()?.isCollapsed) onQuote(null);
    };
    document.addEventListener("mouseup", settle);
    document.addEventListener("touchend", settle);
    document.addEventListener("selectionchange", clear);
    return () => {
      document.removeEventListener("mouseup", settle);
      document.removeEventListener("touchend", settle);
      document.removeEventListener("selectionchange", clear);
    };
  }, [ref, onQuote]);
}
