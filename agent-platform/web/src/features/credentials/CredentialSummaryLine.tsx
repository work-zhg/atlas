"use client";

import { Icon, Rich } from "@atlas/ui";
import { Button } from "antd";
import Link from "next/link";

import { t } from "@/i18n";
import { ownerHref, useCredentialSummary } from "@/api/credentials";

export function CredentialSummaryLine({ agentId, actsAsItself }: { agentId: string; actsAsItself: boolean }) {
  const { data } = useCredentialSummary(agentId, actsAsItself);
  if (!actsAsItself) {
    return (
      <p style={{ margin: "8px 0 0", fontSize: 12.5, color: "var(--fg-3)" }}>
        <Rich>{t.rich("credential.summaryOwn", { a: (said) => <Link href="/credentials">{said}</Link> })}</Rich>
      </p>
    );
  }
  if (!data) return null;
  return (
    <div style={{ marginTop: 12, padding: "10px 12px", border: "1px solid var(--line)", borderRadius: 10 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
        <b style={{ flex: 1, fontSize: 13.5 }}>{t("credential.summaryTitle")}</b>
        {data.can_manage && data.owner_ref && (
          <Link href={ownerHref(data.owner_ref)}>
            <Button size="small" icon={<Icon name="key" size={14} />}>
              {t("credential.goSet")}
            </Button>
          </Link>
        )}
      </div>
      <div style={{ marginTop: 4, fontSize: 12.5, color: "var(--fg-3)" }}>
        {t("credential.summaryCount", { count: data.count, note: data.use_shared ? t("credential.usesShared") : t("credential.notUsesShared") })}
        {data.can_manage ? "" : t("credential.ownerOnly")}
      </div>
    </div>
  );
}
