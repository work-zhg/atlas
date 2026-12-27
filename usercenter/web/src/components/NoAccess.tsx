"use client";

import { Button, Result } from "antd";
import Link from "next/link";

import { itemOf, landingPath } from "@/components/shell/nav";
import type { Me } from "@/lib/types";

export function NoAccess({ me, pathname }: { me: Me; pathname: string }) {
  const label = itemOf(pathname)?.item.label;
  return (
    <Result
      status="403"
      title={label ? `你没有查看「${label}」的权限` : "你没有查看这一页的权限"}
      subTitle={`需要的话，请「${me.tenant.name}」的用户中心管理员给你授予相应的角色。`}
      extra={
        <Link href={landingPath(me)}>
          <Button type="primary">回到首页</Button>
        </Link>
      }
    />
  );
}
