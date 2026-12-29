/// <reference path="../novnc.d.ts" />
"use client";

import { copyText, errorText } from "@atlas/ui";
import { Button } from "antd";
import { type RefObject, useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { t } from "../i18n";
import { useBrowserClipboard, useBrowserViewUrl } from "../api/browser";
import { useAtlasClient } from "../client";
import styles from "./chat.module.css";

interface Props {
  threadId: string;
  interactive: boolean;
  height?: number | string;
}

type ViewState =
  | { phase: "connecting" }
  | { phase: "connected" }
  | { phase: "closed"; message: string };

interface Remote {
  viewOnly: boolean;
  disconnect(): void;
  focus(): void;
  sendKey(keysym: number, code: string | null, down?: boolean): void;
}

const XK_CONTROL_L = 0xffe3;
const XK_V = 0x0076;
const COPY_SETTLE_MS = 300;
const PASTE_FALLBACK_MS = 150;

export function BrowserView({ threadId, interactive, height = 480 }: Props) {
  const url = useBrowserViewUrl(threadId);
  const client = useAtlasClient();
  const refreshedRef = useRef(false);
  const frame = useRef<HTMLDivElement>(null);
  const screen = useRef<HTMLDivElement>(null);
  const rfbRef = useRef<Remote | null>(null);
  const [state, setState] = useState<ViewState>({ phase: "connecting" });
  const [attempt, setAttempt] = useState(0);
  const [full, setFull] = useState(false);
  const [notice, setNotice] = useState<ReactNode>(null);

  const notify = useCallback((text: ReactNode) => setNotice(text), []);
  useEffect(() => {
    if (!notice) return undefined;
    const t = window.setTimeout(() => setNotice(null), 3000);
    return () => window.clearTimeout(t);
  }, [notice]);

  useEffect(() => {
    if (!url || !screen.current) return undefined;
    let cancelled = false;
    let ws: WebSocket | null = null;
    setState({ phase: "connecting" });
    void import("@novnc/novnc").then(({ default: RFB }) => {
      if (cancelled || !screen.current) return;
      const sock = new WebSocket(url, ["binary"]);
      sock.binaryType = "arraybuffer";
      let opened = false;
      sock.addEventListener("open", () => {
        opened = true;
        refreshedRef.current = false;
      });
      sock.addEventListener("close", (e) => {
        if (cancelled) return;
        if (!opened && e.code === 1006 && client.refresh && !refreshedRef.current) {
          refreshedRef.current = true;
          void client.refresh().then((ok) => {
            if (ok && !cancelled) setAttempt((n) => n + 1);
            else if (!cancelled) setState({ phase: "closed", message: closeText(e) });
          });
          return;
        }
        setState({ phase: "closed", message: closeText(e) });
      });
      ws = sock;
      const rfb = new RFB(screen.current, sock);
      rfb.scaleViewport = true;
      rfb.resizeSession = false;
      rfb.background = "#f4f5f7";
      rfb.viewOnly = !interactive;
      rfb.addEventListener("connect", () => {
        if (!cancelled) setState({ phase: "connected" });
      });
      rfbRef.current = rfb;
    });
    return () => {
      cancelled = true;
      try {
        rfbRef.current?.disconnect();
      } catch {
      }
      rfbRef.current = null;
      if (ws && (ws.readyState === WebSocket.CONNECTING || ws.readyState === WebSocket.OPEN)) ws.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, attempt]);

  useEffect(() => {
    if (rfbRef.current) rfbRef.current.viewOnly = !interactive;
  }, [interactive, state.phase]);

  useRemoteKeys(frame, rfbRef, interactive && state.phase === "connected", threadId, notify);

  useEffect(() => {
    const sync = () => setFull(document.fullscreenElement === frame.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  const toggleFull = () => {
    if (document.fullscreenElement) {
      void document.exitFullscreen();
      return;
    }
    frame.current
      ?.requestFullscreen()
      .then(() => rfbRef.current?.focus())
      .catch(() => notify(t("browser.noFullscreen")));
  };

  return (
    <div ref={frame} className={styles.browserView} style={{ height }}>
      <div className={styles.browserBar}>
        <span className={styles.browserBadge}>{interactive ? t("browser.interactive") : t("browser.viewOnly")}</span>
        <span className={styles.browserHint}>
          {notice ?? (interactive ? t("browser.clipboardHint") : t("browser.agentWorking"))}
        </span>
        <Button size="small" type="text" onClick={toggleFull}>
          {full ? t("browser.exitFullscreen") : t("browser.fullscreen")}
        </Button>
      </div>
      <div className={styles.browserStage}>
        <div ref={screen} className={styles.browserScreen} />
        {state.phase !== "connected" && (
          <div className={styles.browserOverlay}>
            {state.phase === "connecting" ? (
              <span>{t("browser.connecting")}</span>
            ) : (
              <>
                <span>{state.message}</span>
                <Button size="small" onClick={() => setAttempt((n) => n + 1)}>
                  {t("browser.reconnect")}
                </Button>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function useRemoteKeys(
  frame: RefObject<HTMLDivElement | null>,
  rfb: RefObject<Remote | null>,
  enabled: boolean,
  threadId: string,
  notify: (text: ReactNode) => void,
) {
  const clipboard = useBrowserClipboard(threadId);
  useEffect(() => {
    const el = frame.current;
    if (!enabled || !el) return undefined;
    let ctrlDown = false;
    let copyTimer: number | undefined;
    let pasteFallback: number | undefined;

    const copyOut = async () => {
      let text: string;
      try {
        text = await clipboard.read();
      } catch (err) {
        notify(errorText(err, t("browser.copyFailed")));
        return;
      }
      if (!text) return;
      if (await copyText(text)) {
        notify(t("browser.copied"));
      } else {
        notify(t("browser.clipboardBlocked"));
      }
    };

    const pressPaste = () => {
      const remote = rfb.current;
      if (!remote) return;
      const held = ctrlDown;
      if (!held) remote.sendKey(XK_CONTROL_L, "ControlLeft", true);
      remote.sendKey(XK_V, "KeyV");
      if (!held) remote.sendKey(XK_CONTROL_L, "ControlLeft", false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      const remote = rfb.current;
      if (!remote) return;
      if (isMeta(e.code)) {
        e.stopPropagation();
        if (!e.repeat) remote.sendKey(XK_CONTROL_L, "ControlLeft", true);
        ctrlDown = true;
        return;
      }
      if (isControl(e.code)) {
        ctrlDown = true;
        return;
      }
      const shortcut = (e.ctrlKey || e.metaKey) && !e.altKey;
      if (shortcut && e.code === "KeyV") {
        e.stopPropagation();
        window.clearTimeout(pasteFallback);
        pasteFallback = window.setTimeout(pressPaste, PASTE_FALLBACK_MS);
        return;
      }
      if (shortcut && (e.code === "KeyC" || e.code === "KeyX")) {
        window.clearTimeout(copyTimer);
        copyTimer = window.setTimeout(() => void copyOut(), COPY_SETTLE_MS);
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      if (isMeta(e.code)) {
        e.stopPropagation();
        rfb.current?.sendKey(XK_CONTROL_L, "ControlLeft", false);
        ctrlDown = false;
      } else if (isControl(e.code)) {
        ctrlDown = false;
      }
    };
    const onPaste = (e: ClipboardEvent) => {
      window.clearTimeout(pasteFallback);
      e.preventDefault();
      const text = e.clipboardData?.getData("text/plain") ?? "";
      if (!text) {
        pressPaste();
        return;
      }
      clipboard.write(text).then(pressPaste, (err: unknown) => notify(errorText(err, t("browser.pasteFailed"))));
    };
    const onBlur = () => {
      if (ctrlDown) rfb.current?.sendKey(XK_CONTROL_L, "ControlLeft", false);
      ctrlDown = false;
    };

    el.addEventListener("keydown", onKeyDown, true);
    el.addEventListener("keyup", onKeyUp, true);
    el.addEventListener("paste", onPaste);
    window.addEventListener("blur", onBlur);
    return () => {
      window.clearTimeout(copyTimer);
      window.clearTimeout(pasteFallback);
      el.removeEventListener("keydown", onKeyDown, true);
      el.removeEventListener("keyup", onKeyUp, true);
      el.removeEventListener("paste", onPaste);
      window.removeEventListener("blur", onBlur);
    };
  }, [enabled, frame, rfb, clipboard, notify]);
}

const isMeta = (code: string) => code === "MetaLeft" || code === "MetaRight";
const isControl = (code: string) => code === "ControlLeft" || code === "ControlRight";

function closeText(e: CloseEvent): string {
  if (e.reason) return e.reason;
  if (e.code === 1006) return t("browser.cantConnect");
  return t("browser.disconnected");
}
