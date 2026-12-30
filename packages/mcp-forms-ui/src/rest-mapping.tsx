"use client";

import { DataTable, Rich } from "@atlas/ui";
import { Button, Input, InputNumber, Select, Tooltip } from "antd";

import { t } from "./i18n";
import { FormField, MONO, Muted, SectionTitle } from "./fields";
import type { GwEffect, GwRestMapping, GwRestParam } from "./types";

export const REST_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
const PARAM_IN: GwRestParam["in"][] = ["path", "query", "header", "body"];
const PARAM_TYPES = ["string", "integer", "number", "boolean", "array", "object"];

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

export function previewSchema(params: GwRestParam[]): Record<string, unknown> {
  const properties: Record<string, unknown> = {};
  const required: string[] = [];
  for (const p of params) {
    if (p.fixed) continue;
    properties[p.name] = {
      type: p.type,
      ...(p.type === "array" ? { items: p.items ?? { type: "string" } } : {}),
      ...(p.description ? { description: p.description } : {}),
      ...(p.enum ? { enum: p.enum } : {}),
      ...(p.properties ? { properties: p.properties } : {}),
      ...(p.required_properties?.length ? { required: p.required_properties } : {}),
    };
    if (p.required || p.in === "path") required.push(p.name);
  }
  return { type: "object", properties, ...(required.length ? { required } : {}) };
}

export const annotationsOf = (effect: GwEffect) =>
  effect === "read" ? { readOnlyHint: true } : { readOnlyHint: false, destructiveHint: effect === "destructive" };

export function RestMappingFields({
  value: mapping,
  onChange: setMapping,
  baseUrl,
}: {
  value: GwRestMapping;
  onChange: (next: GwRestMapping) => void;
  baseUrl: string;
}) {
  const setParam = (i: number, patch: Partial<GwRestParam>) =>
    setMapping({ ...mapping, params: mapping.params.map((p, j) => (j === i ? { ...p, ...patch } : p)) });
  return (
    <>
      <SectionTitle>{t("rest.mapping")}</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "140px 1fr", gap: 12 }}>
        <FormField label="Method">
          <Select value={mapping.method} onChange={(method) => setMapping({ ...mapping, method })} options={REST_METHODS.map((m) => ({ value: m, label: m }))} />
        </FormField>
        <FormField
          label={t("common.path")}
          hint={
            <>
              <Rich>{t.rich("rest.pathHint", { baseUrl: <code>{baseUrl}</code>, example: <code>{"{id}"}</code> })}</Rich>
            </>
          }
        >
          <Input value={mapping.path} onChange={(e) => setMapping({ ...mapping, path: e.target.value.trim() })} style={{ fontFamily: MONO }} />
        </FormField>
      </div>
      <DataTable<GwRestParam & { i: number }>
        inset
        rowKey="i"
        dataSource={mapping.params.map((p, i) => ({ ...p, i }))}
        empty={t("rest.noParams")}
        columns={[
          { title: t("common.parameter"), width: 140, render: (_, p) => <Input size="small" value={p.name} onChange={(e) => setParam(p.i, { name: e.target.value.trim() })} /> },
          {
            title: t("auth.where"),
            width: 96,
            render: (_, p) => (
              <Select size="small" style={{ width: "100%" }} value={p.in} onChange={(v) => setParam(p.i, { in: v })} options={PARAM_IN.map((x) => ({ value: x, label: x }))} />
            ),
          },
          {
            title: t("common.type"),
            width: 104,
            render: (_, p) => (
              <Select size="small" style={{ width: "100%" }} value={p.type} onChange={(v) => setParam(p.i, { type: v, enum: undefined, items: undefined, properties: undefined, required_properties: undefined })} options={PARAM_TYPES.map((x) => ({ value: x, label: x }))} />
            ),
          },
          {
            title: t("common.required"),
            width: 50,
            render: (_, p) => (
              <input type="checkbox" checked={p.required || p.in === "path"} disabled={p.in === "path"} onChange={(e) => setParam(p.i, { required: e.target.checked })} />
            ),
          },
          {
            title: t("rest.upstreamField"),
            width: 110,
            render: (_, p) => (
              <Tooltip title={t("rest.upstreamHint")}>
                <Input size="small" value={p.field === p.name ? "" : p.field} placeholder={t("rest.sameName")} onChange={(e) => setParam(p.i, { field: e.target.value.trim() || p.name })} />
              </Tooltip>
            ),
          },
          { title: t("rest.fixedValue"), width: 110, render: (_, p) => <Input size="small" value={p.fixed} placeholder="—" onChange={(e) => setParam(p.i, { fixed: e.target.value })} /> },
          { title: t("rest.forModel"), render: (_, p) => <Input size="small" value={p.description} onChange={(e) => setParam(p.i, { description: e.target.value })} /> },
          {
            title: "",
            width: 50,
            render: (_, p) => (
              <Button size="small" type="link" danger onClick={() => setMapping({ ...mapping, params: mapping.params.filter((_x, j) => j !== p.i) })}>
                {t("common.delete")}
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
          {t("rest.addParam")}
        </Button>
        <Muted>{t("rest.fixedHint")}</Muted>
      </div>
      <SectionTitle>{t("common.result")}</SectionTitle>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label={t("rest.pick")} hint={t("rest.pickHint")}>
          <Input value={mapping.pick} onChange={(e) => setMapping({ ...mapping, pick: e.target.value.trim() })} placeholder="$.items" style={{ fontFamily: MONO }} />
        </FormField>
        <FormField label={t("rest.maxResult")} hint={t("rest.maxResultHint")}>
          <InputNumber min={1} max={1024} value={mapping.limit_kb} onChange={(v) => setMapping({ ...mapping, limit_kb: v ?? 32 })} />
        </FormField>
      </div>
      <Muted>{t("rest.errorHint")}</Muted>
    </>
  );
}
