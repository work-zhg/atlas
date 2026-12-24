"use client";

/**
 * 报错给人看的样子：提示、弹窗、整页失败都用 errorText，不要自己取 error.message
 * （scripts/check_conventions.py 守着）。
 *
 * 服务端出的错（5xx）用户处理不了，只说「系统忙不过来了」，后面跟一个编号：点一下复制，发给运维
 * 就能搜到这次请求在所有服务里的日志。用户自己能处理的（4xx）说明已经写清楚了，不带编号。
 */
import { Alert, Button } from "antd";
import type { MouseEvent, ReactNode } from "react";
import { useState } from "react";

import { copyText } from "./clipboard";
import { CopyGlyph } from "./glyphs";
import styles from "./ui.module.css";

/** 各应用的请求错误（ApiError 之类）都有这两项 */
interface RequestError {
  status: number;
  /** 响应体里的 request_id；没拿到响应时为空 */
  requestId: string;
}

/** 屏幕上只显示前几位：够在截图里认出来，也够在日志里按开头搜；复制的是完整的 */
const SHOWN = 8;

/** 报修要用的编号；用户自己能处理的错误没有 */
export function reportId(error: unknown): string {
  const { status = 0, requestId = "" } = (error ?? {}) as Partial<RequestError>;
  return status >= 500 ? requestId : "";
}

/** 抓到的错误：异常，或者类型未知的（catch 里拿到的 unknown，判过空以后是 {}）。别的对象（比如校验查出的
 * 问题）传进来是写错了，会显示成 [object Object]，所以让它编译不过。 */
type Caught<T> = {} extends T ? T : T extends Error | null | undefined ? T : never;

/** 给人看的一句话。lead 是前半句，如「没有保存成功：」。 */
export function errorText<T>(error: T & Caught<T>, lead = ""): ReactNode {
  const text = lead + (error instanceof Error ? error.message : String(error));
  const id = reportId(error);
  return id ? (
    <>
      {text}
      <RequestId id={id} />
    </>
  ) : (
    text
  );
}

/**
 * 取数失败时占住内容的位置：写明原因，给「重试」。没有错误时什么都不显示。
 *
 * ★ 还没取到过数据就失败了，只显示它，不要同时说「还没有 xx」「没有权限」：用户会以为东西丢了。
 */
export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <Alert
      type="error"
      showIcon
      message={errorText(error)}
      action={
        onRetry && (
          <Button size="small" onClick={onRetry}>
            重试
          </Button>
        )
      }
      style={{ marginBottom: 16 }}
    />
  );
}

function RequestId({ id }: { id: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const copy = async (e: MouseEvent) => {
    e.preventDefault();
    e.stopPropagation(); // 可能在能点的一行、一张卡片里
    setState((await copyText(id)) ? "copied" : "failed");
  };
  return (
    <button type="button" className={styles.requestId} title={`复制编号 ${id}`} onClick={copy}>
      {/* 复制不了就把整串亮出来，让人手动选 */}
      编号 {state === "failed" ? id : id.slice(0, SHOWN)}
      {state === "copied" ? " 已复制" : <CopyGlyph />}
    </button>
  );
}
