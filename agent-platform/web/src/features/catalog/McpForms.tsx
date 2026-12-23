"use client";

/**
 * MCP 服务的表单零件。连接、上游凭据、传身份、REST 接口映射在共享包 @atlas/mcp-forms-ui 里
 * （运营中心「新企业的 MCP 服务」也用），这里转出去；只有 Atlas 用的（发现结果的挑选、详情里的连接信息）
 * 写在这里。
 */
import { DataTable, errorText } from "@atlas/ui";
import { EffectTag, STREAM_LABEL, TLS_LABEL, type GwKind, str } from "@atlas/mcp-forms-ui";
import { Alert, Tag } from "antd";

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

export const fmtTime = (at: string | null | undefined) => (at ? at.slice(0, 16).replace("T", " ") : "—");

export function connectionRows(kind: GwKind, c: Record<string, unknown>): [string, React.ReactNode][] {
  if (kind === "mcp")
    return [
      ["地址", <code key="u">{str(c.url)}</code>],
      ["传输", c.transport === "sse" ? "SSE（旧版协议）" : "Streamable HTTP"],
      ["工具", "定时从服务同步"],
    ];
  if (kind === "rest")
    return [
      ["Base URL", <code key="b">{str(c.base_url)}</code>],
      ["接口定义", c.spec_url ? <code key="s">OpenAPI · {str(c.spec_url)}</code> : "手工定义"],
      ["请求与响应", "JSON；非 2xx 作为工具错误返回（isError），超过结果上限截断"],
    ];
  const services = Array.isArray(c.services) ? (c.services as string[]) : [];
  return [
    ["地址", <code key="a">{str(c.address)}</code>],
    ["传输安全", TLS_LABEL[str(c.tls)] ?? str(c.tls)],
    ["方法发现", c.discovery === "descriptor" ? "描述文件" : "服务端反射"],
    ["服务", services.length ? <code key="sv">{services.join("、")}</code> : "—"],
    ["流式", "支持一元和服务端流（消息合并成数组返回）；不支持客户端流、双向流"],
  ];
}

// ═══════════════════════════════════════════════ 发现结果

/** 发现后默认勾选：支持的都勾上，REST 的 DELETE 除外（破坏性，让管理员自己决定） */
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
          服务 <code>{found.services.join("、")}</code>（grpc.health、grpc.reflection 等系统服务不列出）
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
            title: mcp ? "工具" : found.kind === "rest" ? "接口" : "方法",
            render: (_, t) => (
              <span>
                <code>{t.label}</code>
                {t.stream && t.stream !== "unary" && <Tag style={{ marginLeft: 6 }}>{STREAM_LABEL[t.stream] ?? t.stream}</Tag>}
              </span>
            ),
          },
          ...(mcp
            ? []
            : [{ title: "工具名", width: 180, render: (_: unknown, t: GwDiscoveredTool) => (t.unsupported ? "—" : <code>{t.name}</code>) }]),
          {
            title: mcp ? "副作用（上游注解）" : "副作用",
            width: 130,
            render: (_, t) => (t.unsupported ? <span className={styles.muted}>不支持</span> : <EffectTag effect={t.effect} />),
          },
          {
            title: "说明",
            render: (_, t) => (
              <span className={styles.muted} style={{ fontSize: 12 }}>
                {t.unsupported ? `不支持：${t.unsupported}` : t.exists ? "服务里已有同名工具" : t.description}
                {t.issues.length > 0 && (
                  <Tag color="error" style={{ marginLeft: 6 }} title={t.issues.join("；")}>
                    定义不合规
                  </Tag>
                )}
              </span>
            ),
          },
        ]}
      />
      <div className={styles.muted} style={{ fontSize: 12, marginTop: 8 }}>
        {mcp
          ? `共 ${found.tools.length} 个工具，接入后都能用；不需要的可以接入后停用`
          : `已选 ${picked.length} 个。副作用按${found.kind === "rest" ? " HTTP Method" : "方法名"}推断，描述、副作用登记后都能改${
              found.kind === "grpc" ? "；服务端流的消息合并成数组返回" : ""
            }`}
      </div>
    </>
  );
}

export function DiscoverError({ error }: { error: Error | null }) {
  if (!error) return null;
  return <Alert type="error" showIcon style={{ marginTop: 8 }} message="发现失败" description={errorText(error)} />;
}
