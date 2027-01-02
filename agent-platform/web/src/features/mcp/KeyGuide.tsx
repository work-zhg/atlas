"use client";

import { ErrorBox } from "@atlas/ui";
import { Segmented } from "antd";
import Link from "next/link";
import { useState } from "react";

import { type GwMe, type GwService, useGwServices } from "@/api/mcp-gateway";
import { Block } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { CopyButton } from "./KeysPage";
import styles from "./mcp.module.css";
import { ownersText } from "./words";

type App = "claude" | "cursor" | "other";

const APPS: { value: App; label: string }[] = [
  { value: "claude", label: "Claude Code" },
  { value: "cursor", label: "Cursor" },
  { value: "other", label: t("mcpKey.otherTools") },
];

const HOW: Record<App, string> = {
  claude: t("mcpKey.runInTerminal"),
  cursor: t("mcpKey.writeToCursor"),
  other: t("mcpKey.fillAddress"),
};

const canUse = (one: GwService) => one.my.scope !== "none";

function configFor(app: App, services: GwService[], base: string, key: string): string {
  const url = (one: GwService) => `${base}/mcp/${one.name}`;
  const bearer = `Bearer ${key}`;
  switch (app) {
    case "claude":
      return services
        .map((one) => `claude mcp add --transport http ${one.name} ${url(one)} --header "Authorization: ${bearer}"`)
        .join("\n");
    case "cursor":
      return JSON.stringify(
        { mcpServers: Object.fromEntries(services.map((one) => [one.name, { url: url(one), headers: { Authorization: bearer } }])) },
        null,
        2,
      );
    default:
      return services.map((one) => `${one.display_name}\n${url(one)}\nAuthorization: ${bearer}`).join("\n\n");
  }
}

export function KeyGuide({ me, secret }: { me: GwMe; secret?: string }) {
  const servicesQ = useGwServices();
  const [app, setApp] = useState<App>("claude");
  const enabled = (servicesQ.data ?? []).filter((one) => one.status === "enabled");
  const usable = enabled.filter(canUse);
  const text = configFor(app, usable, me.public_url ?? t("mcpKey.unknownAddress"), secret ?? t("mcpKey.keyHere"));
  const sorted = [...usable, ...enabled.filter((one) => !canUse(one))];
  if (servicesQ.error) return <ErrorBox error={servicesQ.error} onRetry={() => void servicesQ.refetch()} />;
  return (
    <>
      <Block>
        <div className={styles.groupHead}>
          <b>{t("mcpKey.addToTool")}</b>
          <Segmented<App> value={app} onChange={setApp} options={APPS} />
        </div>
        {usable.length > 0 ? (
          <>
            <div className={styles.hint}>{HOW[app]}</div>
            <div className={styles.command}>
              <pre>{text}</pre>
              <CopyButton text={text} />
            </div>
          </>
        ) : (
          servicesQ.data && <p className={styles.hint}>{t("mcpKey.noServices")}</p>
        )}
      </Block>
      {sorted.length > 0 && (
        <Block>
          <b>{t("mcpKey.access")}</b>
          <ul className={styles.members}>
            {sorted.map((one) => (
              <li key={one.name}>
                <b>{one.display_name}</b>
                <Access service={one} />
              </li>
            ))}
          </ul>
        </Block>
      )}
    </>
  );
}

function Access({ service }: { service: GwService }) {
  const { my } = service;
  if (canUse(service)) {
    const count = my.scope === "tools" ? my.tools.length : service.active_tool_count;
    return <span className={styles.faint}>{t("scope.toolCount", { count })}</span>;
  }
  if (!my.owner) return <span className={styles.faint}>{t("mcpKey.noAccessAsk", { owners: ownersText(service) })}</span>;
  return (
    <>
      <span className={styles.faint}>{t("mcpKey.noAccess")}</span>
      <Link href={`/mcp/services/${service.name}?tab=scope`}>{t("mcp.setUp")}</Link>
    </>
  );
}
