"use client";

import { Button, Result } from "antd";
import Link from "next/link";
import type { ReactNode } from "react";

export function NoAccessPage({ children }: { children?: ReactNode }) {
  return (
    <Result
      status="403"
      title="没有权限查看这一页"
      subTitle={children ?? "需要时请联系企业管理员给你授权。"}
      extra={
        <Link href="/">
          <Button type="primary">回到首页</Button>
        </Link>
      }
      style={{ margin: "auto" }}
    />
  );
}
