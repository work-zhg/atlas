"use client";

/**
 * 手工定义的 REST 接口：一个工具映射到哪个 Method + 路径、参数怎么传、结果取哪部分。
 * Atlas 服务详情里「添加接口 / 编辑工具」，运营中心「新企业的 MCP 服务」的手工接口共用。
 */
import { Button, Input, InputNumber, Select, Table, Tooltip } from "antd";

import { FormField, MONO, Muted, SectionTitle } from "./fields";
import type { GwEffect, GwRestMapping, GwRestParam } from "./types";

export const REST_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
const PARAM_IN: GwRestParam["in"][] = ["path", "query", "header", "body"];
const PARAM_TYPES = ["string", "integer", "number", "boolean", "array", "object"];

/** 存着的映射（可能缺字段）→ 表单值 */
export function restMappingOf(raw: Record<string, unknown> | null | undefined): GwRestMapping {
  const m = (raw ?? {}) as Partial<GwRestMapping>;
  return {
    method: m.method ?? "GET",
    path: m.path ?? "/",
    params: (m.params ?? []).map((p) => ({ ...p })),
    pick: m.pick ?? "",
    limit_kb: m.limit_kb ?? 32,
  };
}

/** 和网关生成 tools/list 的规则一致：固定值的参数不出现在工具参数里 */
export function previewSchema(params: GwRestParam[]): Record<string, unknown> {
  const properties: Record<string, unknown> = {};
  const required: string[] = [];
  for (const p of params) {
    if (p.fixed) continue;
    properties[p.name] = {
      type: p.type,
      ...(p.type === "array" ? { items: { type: "string" } } : {}),
      ...(p.description ? { description: p.description } : {}),
    };
    if (p.required || p.in === "path") required.push(p.name);
  }
  return { type: "object", properties, ...(required.length ? { required } : {}) };
}

export const annotationsOf = (effect: GwEffect) =>
  effect === "read" ? { readOnlyHint: true } : { readOnlyHint: false, destructiveHint: effect === "destructive" };

/** 请求映射、参数表、结果：受控，value 就是网关要的 mapping */
export function RestMappingFields({
  value: mapping,
  onChange: setMapping,
  baseUrl,
}: {
  value: GwRestMapping;
  onChange: (next: GwRestMapping) => void;
  /** 服务的 Base URL：路径是相对它的 */
  baseUrl: string;
}) {
  const setParam = (i: number, patch: Partial<GwRestParam>) =>
    setMapping({ ...mapping, params: mapping.params.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  return (
    <>
      <SectionTitle>请求映射</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "140px 1fr", gap: 12 }}>
        <FormField label="Method">
          <Select value={mapping.method} onChange={(method) => setMapping({ ...mapping, method })} options={REST_METHODS.map((m) => ({ value: m, label: m }))} />
        </FormField>
        <FormField
          label="路径"
          hint={
            <>
              相对 Base URL <code>{baseUrl}</code>；<code>{"{id}"}</code> 这样的占位符取位置为 path 的参数
            </>
          }
        >
          <Input value={mapping.path} onChange={(e) => setMapping({ ...mapping, path: e.target.value.trim() })} style={{ fontFamily: MONO }} />
        </FormField>
      </div>
      <Table<GwRestParam & { i: number }>
        size="small"
        rowKey="i"
        pagination={false}
        dataSource={mapping.params.map((p, i) => ({ ...p, i }))}
        locale={{ emptyText: "没有参数" }}
        columns={[
          { title: "参数", width: 140, render: (_, p) => <Input size="small" value={p.name} onChange={(e) => setParam(p.i, { name: e.target.value.trim() })} /> },
          {
            title: "位置",
            width: 96,
            render: (_, p) => (
              <Select size="small" style={{ width: "100%" }} value={p.in} onChange={(v) => setParam(p.i, { in: v })} options={PARAM_IN.map((x) => ({ value: x, label: x }))} />
            ),
          },
          {
            title: "类型",
            width: 104,
            render: (_, p) => (
              <Select size="small" style={{ width: "100%" }} value={p.type} onChange={(v) => setParam(p.i, { type: v })} options={PARAM_TYPES.map((x) => ({ value: x, label: x }))} />
            ),
          },
          {
            title: "必填",
            width: 50,
            render: (_, p) => (
              <input type="checkbox" checked={p.required || p.in === "path"} disabled={p.in === "path"} onChange={(e) => setParam(p.i, { required: e.target.checked })} />
            ),
          },
          {
            title: "上游字段",
            width: 110,
            render: (_, p) => (
              <Tooltip title="发给上游时用的名字，缺省同参数名；$ = 整个请求体">
                <Input size="small" value={p.field === p.name ? "" : p.field} placeholder="同参数名" onChange={(e) => setParam(p.i, { field: e.target.value.trim() || p.name })} />
              </Tooltip>
            ),
          },
          { title: "固定值", width: 110, render: (_, p) => <Input size="small" value={p.fixed} placeholder="—" onChange={(e) => setParam(p.i, { fixed: e.target.value })} /> },
          { title: "说明（给模型看）", render: (_, p) => <Input size="small" value={p.description} onChange={(e) => setParam(p.i, { description: e.target.value })} /> },
          {
            title: "",
            width: 50,
            render: (_, p) => (
              <Button size="small" type="link" danger onClick={() => setMapping({ ...mapping, params: mapping.params.filter((_x, j) => j !== p.i) })}>
                删除
              </Button>
            ),
          },
        ]}
      />
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 8 }}>
        <Button
          size="small"
          onClick={() =>
            setMapping({
              ...mapping,
              params: [...mapping.params, { name: "", in: "query", type: "string", required: false, fixed: "", description: "", field: "" }],
            })
          }
        >
          ＋ 添加参数
        </Button>
        <Muted>填了固定值的参数每次都按固定值调用，模型看不到它</Muted>
      </div>
      <SectionTitle>结果</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label="只取响应里的字段（可选）" hint="JSONPath，如 $.items；不填返回整个响应体">
          <Input value={mapping.pick} onChange={(e) => setMapping({ ...mapping, pick: e.target.value.trim() })} placeholder="$.items" style={{ fontFamily: MONO }} />
        </FormField>
        <FormField label="结果上限（KB）" hint="超过截断，并在结果里注明">
          <InputNumber min={1} max={1024} value={mapping.limit_kb} onChange={(v) => setMapping({ ...mapping, limit_kb: v ?? 32 })} />
        </FormField>
      </div>
      <Muted>非 2xx 响应作为工具错误返回（isError = true，带状态码和响应摘要）。</Muted>
    </>
  );
}
