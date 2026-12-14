/**
 * 进行中的计时（思考、等模型开口）：网页与手机 App 共用，只用 React，不碰 DOM。
 */
import { useEffect, useRef, useState } from "react";

/** 刚发生的事件和本机时间差在这以内，当作时钟偏差、网络延迟，从 0 计 */
const FRESH_MS = 2000;

/**
 * 从 sinceMs（服务端时间）起过了多久，running 时每 250ms 刷新。
 *
 * ★ 服务端和本机的时钟可能差几秒：直接拿本机时间减服务端时间，一开始就可能是「11 秒」或卡在 0。
 *   以本机第一次看到它的时刻为起点；差得多（刷新后接上一块进行中的思考）才把已经过去的算上。
 */
export function useElapsed(sinceMs: number, running: boolean): number {
  const anchor = useRef<{ since: number; local: number; offset: number } | null>(null);
  if (anchor.current?.since !== sinceMs) {
    const local = Date.now();
    const behind = local - sinceMs;
    anchor.current = { since: sinceMs, local, offset: behind > FRESH_MS ? behind : 0 };
  }
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(id);
  }, [running]);
  const a = anchor.current;
  return Math.max(0, a.offset + now - a.local);
}
