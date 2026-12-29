"use client";

import { DataTable, errorText, Rich } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { EffectTag, STREAM_LABEL, TLS_LABEL, type GwKind, str } from "@atlas/mcp-forms-ui";
import { Alert, Tag } from "antd";

import { t } from "@/i18n";
import type { GwDiscovered, GwDiscoveredTool } from "@/api/mcp-gateway";
import styles from "./catalog.module.css";

export {
  type Connection,
  ConnectionFields,
  CredentialFields,
  DescriptorUpload,
  EffectTag,
  FormField,
  IdentityCheckbox,
  KindTag,
  STREAM_LABEL,
  VisibilityTag,
  connectionBody,
  connectionOf,
  credentialBody,
  credentialLabel,
  credentialOf,
  emptyConnection,
} from "@atlas/mcp-forms-ui";

export function connectionRows(kind: GwKind, c: Record<string, unknown>): [string, React.ReactNode][] {
  if (kind === "mcp")
    return [
      [t("common.address"), <code key="u">{str(c.url)}</code>],
      [t("gateway.transport"), c.transport === "sse" ? t("gateway.sse") : "Streamable HTTP"],
      [t("studio.tools"), t("gateway.syncOnSchedule")],
    ];
  if (kind === "rest")
    return [
      ["Base URL", <code key="b">{str(c.base_url)}</code>],
      [t("gateway.apiDefinition"), c.spec_url ? <code key="s">OpenAPI · {str(c.spec_url)}</code> : t("gateway.manual")],
      [t("gateway.requestResponse"), t("gateway.requestResponseHint")],
    ];
  const services = Array.isArray(c.services) ? (c.services as string[]) : [];
  return [
    [t("common.address"), <code key="a">{str(c.address)}</code>],
    [t("gateway.transportSecurity"), TLS_LABEL[str(c.tls)] ?? str(c.tls)],
    [t("gateway.methodDiscovery"), c.discovery === "descriptor" ? t("gateway.descriptorFile") : t("gateway.serverReflection")],
    [t("nav.services"), services.length ? <code key="sv">{services.join(t("common.listSeparator"))}</code> : "—"],
    [t("gateway.streaming"), t("gateway.streamingHint")],
  ];
}

export function defaultPicked(found: GwDiscovered): string[] {
  return found.tools
    .filter((t) => !t.unsupported && !t.exists && !(found.kind === "rest" && t.label.startsWith("DELETE ")))
    .map((t) => t.key);
}

export function DiscoveredTable({
  found,
  picked,
  onPick,
}: {
  found: GwDiscovered;
  picked: string[];
  onPick: (keys: string[]) => void;
}) {
  const mcp = found.kind === "mcp";
  const pickable = (t: GwDiscoveredTool) => !mcp && !t.unsupported && !t.exists;
  return (
    <>
      {found.kind === "grpc" && found.services.length > 0 && (
        <div className={styles.muted} style={{ marginBottom: 8 }}>
          <Rich>{t.rich("gateway.servicesFound", { services: <code>{found.services.join(t("common.listSeparator"))}</code> })}</Rich>
        </div>
      )}
      <DataTable<GwDiscoveredTool>
        inset
        rowKey="key"
        dataSource={found.tools}
        scroll={{ y: 320 }}
        rowSelection={
          mcp
            ? undefined
            : {
                selectedRowKeys: picked,
                onChange: (keys) => onPick(keys as string[]),
                getCheckboxProps: (t) => ({ disabled: !pickable(t) }),
              }
        }
        columns={[
          {
            title: mcp ? t("studio.tools") : found.kind === "rest" ? t("gateway.api") : t("gateway.method"),
            render: (_, t) => (
              <span>
                <code>{t.label}</code>
                {t.stream && t.stream !== "unary" && <Tag style={{ marginLeft: 6 }}>{STREAM_LABEL[t.stream]}</Tag>}
              </span>
            ),
          },
          ...(mcp
            ? []
            : [{ title: t("gateway.toolName"), width: 180, render: (_: unknown, t: GwDiscoveredTool) => (t.unsupported ? "—" : <code>{t.name}</code>) }]),
          {
            title: mcp ? t("gateway.upstreamEffect") : t("gateway.effect"),
            width: 130,
            render: (_, one) => (one.unsupported ? <span className={styles.muted}>{t("common.unsupported")}</span> : <EffectTag effect={one.effect} />),
          },
          {
            title: t("common.notes"),
            render: (_, one) => (
              <span className={styles.muted} style={{ fontSize: 12 }}>
                {one.unsupported ? t("gateway.notSupported", { reason: one.unsupported }) : one.exists ? t("gateway.nameExists") : one.description}
                {one.issues.length > 0 && (
                  <Tag color="error" style={{ marginLeft: 6 }} title={clauses(one.issues)}>
                    {t("mcp.invalidDefinition")}
                  </Tag>
                )}
              </span>
            ),
          },
        ]}
      />
      <div className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
        {mcp
          ? t("gateway.toolsFound", { count: found.tools.length })
          : t("gateway.toolsPicked", { count: picked.length, basis: found.kind === "rest" ? " HTTP Method" : t("gateway.basisMethodName"), note: found.kind === "grpc" ? t("gateway.streamCombinedNote") : "" })}
      </div>
    </>
  );
}

export function DiscoverError({ error }: { error: Error | null }) {
  if (!error) return null;
  return <Alert type="error" showIcon style={{ marginTop: 8 }} message={t("gateway.discoverFailed")} description={errorText(error)} />;
}
