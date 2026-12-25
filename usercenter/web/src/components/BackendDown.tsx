"use client";

import { errorText } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Button, Result } from "antd";


export function isAuthRedirect(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 401 || e.code === "PASSWORD_CHANGE_REQUIRED");
}

export function BackendDown({ error, onRetry, retrying }: { error: unknown; onRetry: () => void; retrying?: boolean }) {
  const status = error instanceof ApiError ? error.status : 0;
  const gateway = status === 502 || status === 503 || status === 504;
  return (
    <Result
      status="warning"
      style={{ marginTop: 80 }}
      title={gateway || !status ? "服务暂时不可用" : "加载失败"}
      subTitle={
        status ? errorText(error) : "后端服务没有响应（可能未启动或正在重启），请稍后重试；持续出现请联系管理员。"
      }
      extra={
        <Button type="primary" loading={retrying} onClick={onRetry}>
          重试
        </Button>
      }
    />
  );
}
