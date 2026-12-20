"use client";

/**
 * 个人设置在用户中心的个人中心（个人资料、改密码）：这里直接转过去。
 * ★ 原来的通知绑定（企业微信 / 钉钉 / 邮箱）后端还没实现，不放出来。
 */
import { useEffect } from "react";

import { Loading } from "@/components/ui";
import { ucProfileUrl } from "@atlas/shell-ui";

export default function MePage() {
  useEffect(() => window.location.replace(ucProfileUrl()), []);
  return <Loading />;
}
