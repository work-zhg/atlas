"use client";

/**
 * 智能体编辑页「高级设置 › 访问权限」下的一行凭据摘要（原型 credentials.html #/agent）。
 *
 * 以智能体自己的身份运行：几项凭据、用不用共享凭据，所有者能跳到凭据管理里这个数字员工；
 * 以使用者的身份运行：一句话说明用每个使用者自己的凭据。
 */
import { Button } from "antd";
import Link from "next/link";

import { ownerHref, useCredentialSummary } from "@/api/credentials";
import { Icon } from "@/components/Icon";

export function CredentialSummaryLine({ agentId, actsAsItself }: { agentId: string; actsAsItself: boolean }) {
  const { data } = useCredentialSummary(agentId, actsAsItself);
  if (!actsAsItself) {
    return (
      <p style={{ margin: "8px 0 0", fontSize: 12.5, color: "var(--fg-3)" }}>
        访问代码仓库、私服时，用每个使用者自己的凭据（<Link href="/credentials">凭据管理 › 我的凭据</Link>）
      </p>
    );
  }
  if (!data) return null;
  return (
    <div style={{ marginTop: 12, padding: "10px 12px", border: "1px solid var(--line)", borderRadius: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <b style={{ flex: 1, fontSize: 13.5 }}>凭据和代码仓库账号</b>
        {data.can_manage && data.owner_ref && (
          <Link href={ownerHref(data.owner_ref)}>
            <Button size="small" icon={<Icon name="key" size={14} />}>
              在凭据管理中设置
            </Button>
          </Link>
        )}
      </div>
      <div style={{ marginTop: 4, fontSize: 12.5, color: "var(--fg-3)" }}>
        {data.count} 项凭据{data.use_shared ? " · 使用共享凭据" : " · 不用共享凭据"}
        {data.can_manage ? "" : " · 只有所有者能设置"}
      </div>
    </div>
  );
}
