"use client";

import { App } from "antd";
import { useEffect } from "react";

function plainClick(e: MouseEvent): boolean {
  return e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;
}

export function linkLeavingPage(e: MouseEvent, here: Location): HTMLAnchorElement | null {
  if (!plainClick(e)) return null;
  const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
  if (!a || a.hasAttribute("download") || (a.target && a.target !== "_self")) return null;
  const to = new URL(a.href, here.href);
  return to.origin === here.origin && to.pathname + to.search === here.pathname + here.search ? null : a;
}

export function useLeaveGuard(dirty: boolean, what = "改的内容还没有保存") {
  const { modal } = App.useApp();
  useEffect(() => {
    if (!dirty) return;
    let passing = false;
    const onUnload = (e: BeforeUnloadEvent) => {
      if (!passing) e.preventDefault();
    };
    const onClick = (e: MouseEvent) => {
      if (passing) return;
      const link = linkLeavingPage(e, window.location);
      if (!link) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      modal.confirm({
        title: "离开这个页面？",
        content: `${what}，离开以后就没有了。`,
        okText: "不保存，离开",
        okButtonProps: { danger: true },
        cancelText: "留在这里",
        onOk: () => {
          passing = true;
          if (link.isConnected) link.click();
          else window.location.assign(link.href);
        },
      });
    };
    window.addEventListener("beforeunload", onUnload);
    document.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("beforeunload", onUnload);
      document.removeEventListener("click", onClick, true);
    };
  }, [dirty, modal, what]);
}
