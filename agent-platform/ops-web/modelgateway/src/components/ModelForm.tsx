"use client";

import { effortOptions, INTERFACE_LABEL, ParamSpecsEditor, THINKING_OPTIONS } from "@atlas/model-params-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Collapse, Form, Input, InputNumber, Select, Tooltip } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { gateway, MODELS, useCatalog, useProviders } from "@/lib/api";
import type { OpsMarketModel, ProbeResult } from "@/lib/types";

import { ProbeAlert } from "./tags";

type Caps = OpsMarketModel["caps"];

interface FormValues {
  provider: string;
  upstream_model: string;
  format?: string;
  endpoint?: string;
  secret?: string;
  display_name: string;
  name: string;
  interfaces: Caps["interfaces"];
  context_window: number | null;
  tools: boolean;
  vision: boolean;
  inline_notes: boolean;
  inline_tools: boolean;
  thinking: Caps["thinking"];
  description?: string;
  price_input: number | null;
  price_output: number | null;
  price_cache_hit: number | null;
  rpm: number | null;
  concurrency: number | null;
  param_style?: string;
  egress: "direct" | "proxy";
  max_output: number | null;
  history_thinking: Caps["history_thinking"];
  off_max_effort: Caps["off_max_effort"];
  params: Caps["params"];
}

const full = { width: "100%" };
const TYPES = (["chat", "embedding", "rerank"] as const).map((value) => ({ value, label: INTERFACE_LABEL[value] }));

const BLANK: Partial<FormValues> = {
  interfaces: ["chat"],
  tools: true,
  vision: false,
  inline_notes: false,
  inline_tools: false,
  thinking: "none",
  params: [],
  history_thinking: "strip",
  egress: "direct",
  rpm: 20,
  concurrency: 2,
};

function valuesOf(m: OpsMarketModel): Partial<FormValues> {
  const [format, endpoint] = Object.entries(m.upstream.endpoints)[0] ?? [];
  return {
    ...m.caps,
    provider: m.upstream.provider,
    upstream_model: m.upstream.upstream_model,
    format,
    endpoint,
    display_name: m.display_name,
    name: m.name,
    description: m.description,
    price_input: Number(m.price.input ?? 0),
    price_output: Number(m.price.output ?? 0),
    price_cache_hit: Number(m.price.cache_hit ?? 0),
    rpm: m.limit.rpm,
    concurrency: m.limit.concurrency,
    param_style: m.upstream.param_style || undefined,
    egress: m.upstream.egress,
  };
}

function bodyOf(v: FormValues, m?: OpsMarketModel) {
  return {
    display_name: v.display_name.trim(),
    description: v.description ?? "",
    caps: {
      interfaces: v.interfaces,
      vision: !!v.vision,
      tools: !!v.tools,
      thinking: v.thinking,
      context_window: v.context_window || null,
      max_output: v.max_output || null,
      params: v.params ?? [],
      history_thinking: v.history_thinking,
      off_max_effort: v.off_max_effort ?? null,
      inline_notes: !!v.inline_notes,
      inline_tools: !!v.inline_tools,
    },
    price: { input: v.price_input ?? 0, cache_hit: v.price_cache_hit ?? 0, output: v.price_output ?? 0 },
    provider: v.provider,
    endpoints: v.format ? { [v.format]: (v.endpoint ?? "").trim() } : {},
    upstream_model: v.upstream_model.trim(),
    ...(v.secret ? { secret: v.secret } : m ? {} : { secret: "" }),
    egress: v.egress,
    first_content_timeout_s: m?.upstream.first_content_timeout_s ?? null,
    param_style: v.param_style ?? "",
    limit: { rpm: v.rpm || null, concurrency: v.concurrency || null },
  };
}

export function ModelForm({ model: m, onClose }: { model?: OpsMarketModel; onClose: () => void }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<FormValues>();
  const providers = useProviders();
  const catalog = useCatalog();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [probing, setProbing] = useState(false);
  const [probe, setProbe] = useState<ProbeResult | null>(null);
  const provider = Form.useWatch("provider", form);
  const secret = Form.useWatch("secret", form);
  const chat = (Form.useWatch("interfaces", form) ?? m?.caps.interfaces ?? ["chat"]).includes("chat");
  const spec = providers.data?.find((p) => p.code === provider);
  const formats = spec?.formats ?? Object.keys(m?.upstream.endpoints ?? {});
  const styles = catalog.data?.styles ?? [];
  const needsKey = !!m && !!m.upstream.secret_masked && !secret;

  function pickProvider(code: string) {
    const p = providers.data?.find((x) => x.code === code);
    const format = p?.formats[0];
    form.setFieldsValue({ format, endpoint: format && p?.endpoints[format], egress: p?.overseas ? "proxy" : "direct", param_style: undefined });
  }

  async function submit(v: FormValues) {
    setBusy(true);
    setError(null);
    try {
      if (m) await gateway.patch(`/market/models/${m.id}`, bodyOf(v, m));
      else await gateway.post("/market/models", { ...bodyOf(v), name: v.name.trim() });
      await qc.invalidateQueries({ queryKey: MODELS });
      message.success(m ? t("common.saved") : t("market.listed"));
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function test() {
    setProbe(null);
    setError(null);
    try {
      await form.validateFields(["provider", "upstream_model", "endpoint", "secret"]);
    } catch {
      return;
    }
    setProbing(true);
    try {
      const v = form.getFieldsValue(true) as FormValues;
      const name = v.name?.trim() || "probe";
      setProbe(await gateway.post("/market/models/probe", { ...bodyOf({ ...v, display_name: v.display_name || name }, m), name }));
    } catch (e) {
      setError(e);
    } finally {
      setProbing(false);
    }
  }

  return (
    <FormDrawer title={m ? t("form.editTitle") : t("market.listModel")} width={720} okText={m ? t("common.save") : t("form.list")} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error ?? providers.error} />
      <Form<FormValues>
        form={form}
        layout="vertical"
        initialValues={m ? valuesOf(m) : BLANK}
        scrollToFirstError
        onFinish={(v) => void submit(v)}
      >
        <div className="ops-section">{t("form.upstream")}</div>
        <div className="ops-cols-2">
          <Form.Item name="provider" label={t("model.vendor")} rules={[{ required: true, message: t("form.vendorRequired") }]}>
            <Select
              showSearch
              optionFilterProp="label"
              loading={providers.isLoading}
              placeholder={t("form.chooseVendor")}
              options={(providers.data ?? []).map((p) => ({ value: p.code, label: p.name }))}
              onChange={pickProvider}
            />
          </Form.Item>
          <Form.Item name="upstream_model" label={t("form.upstreamModel")} rules={[{ required: true, whitespace: true, message: t("form.upstreamModelRequired") }]}>
            <Input className="ops-mono" placeholder={t("form.upstreamModelExample")} />
          </Form.Item>
        </div>
        <div className="ops-cols-endpoint">
          <Form.Item name="format" label={t("form.protocol")}>
            <Select
              options={formats.map((f) => ({ value: f, label: f }))}
              onChange={(f: string) => spec && form.setFieldValue("endpoint", (spec.endpoints as Record<string, string>)[f])}
            />
          </Form.Item>
          <Form.Item name="endpoint" label={t("form.baseUrl")} rules={[{ required: spec?.needs_endpoint, message: t("form.baseUrlRequired") }]}>
            <Input className="ops-mono" placeholder="https://" />
          </Form.Item>
        </div>
        <Form.Item label="API Key" required={!m && !spec?.key_optional}>
          <div className="ops-row">
            <Form.Item name="secret" noStyle rules={[{ required: !m && !spec?.key_optional, message: t("form.apiKeyRequired") }]}>
              <Input.Password autoComplete="new-password" placeholder={m?.upstream.secret_masked ? t("form.keepSecret", { masked: m.upstream.secret_masked }) : spec?.key_optional ? t("common.optional") : ""} />
            </Form.Item>
            <Button loading={probing} disabled={needsKey} title={needsKey ? t("form.reenterKey") : undefined} onClick={() => void test()}>
              {t("common.testConnection")}
            </Button>
          </div>
        </Form.Item>
        {probe && <ProbeAlert result={probe} />}

        <div className="ops-section">{t("form.modelInfo")}</div>
        <div className="ops-cols-2">
          <Form.Item name="display_name" label={t("common.displayName")} rules={[{ required: true, whitespace: true, message: t("form.displayNameRequired") }]}>
            <Input maxLength={100} placeholder={t("form.displayNameExample")} />
          </Form.Item>
          <Form.Item
            name="name"
            label={t("form.modelId")}
            tooltip={t("form.modelIdHint")}
            rules={[{ required: !m, pattern: /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/, message: t("form.modelIdRule") }]}
          >
            <Input className="ops-mono" disabled={!!m} placeholder={t("form.upstreamModelExample")} />
          </Form.Item>
          <Form.Item name="interfaces" label={t("common.type")} rules={[{ required: true, message: t("form.typeRequired") }]}>
            <Select mode="multiple" options={TYPES} />
          </Form.Item>
          <Form.Item name="context_window" label={t("form.contextLength")}>
            <InputNumber min={1} style={full} placeholder={t("form.contextExample")} />
          </Form.Item>
        </div>
        {chat && (
          <div className="ops-cols-2">
            <Form.Item label={t("form.capabilities")}>
              <Form.Item name="tools" valuePropName="checked" noStyle>
                <Checkbox>{t("form.toolCalling")}</Checkbox>
              </Form.Item>
              <Form.Item name="vision" valuePropName="checked" noStyle>
                <Checkbox>{t("form.vision")}</Checkbox>
              </Form.Item>
              <Form.Item name="inline_notes" valuePropName="checked" noStyle>
                <Checkbox>
                  <Tooltip title={t("form.inlineNotesHint")}>{t("form.inlineNotes")}</Tooltip>
                </Checkbox>
              </Form.Item>
              <Form.Item name="inline_tools" valuePropName="checked" noStyle>
                <Checkbox>
                  <Tooltip title={t("form.inlineToolsHint")}>{t("form.inlineTools")}</Tooltip>
                </Checkbox>
              </Form.Item>
            </Form.Item>
            <Form.Item name="thinking" label={t("form.thinking")}>
              <Select options={THINKING_OPTIONS} />
            </Form.Item>
          </div>
        )}
        <Form.Item name="description" label={t("common.description")}>
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>

        <Collapse
          ghost
          items={[
            {
              key: "price",
              label: t("form.price"),
              forceRender: true,
              children: (
                <div className="ops-cols-3">
                  <Form.Item name="price_input" label={t("form.input")}>
                    <InputNumber min={0} style={full} placeholder="0" />
                  </Form.Item>
                  <Form.Item name="price_output" label={t("form.output")}>
                    <InputNumber min={0} style={full} placeholder="0" />
                  </Form.Item>
                  <Form.Item name="price_cache_hit" label={t("form.cacheHit")}>
                    <InputNumber min={0} style={full} placeholder="0" />
                  </Form.Item>
                </div>
              ),
            },
            {
              key: "limit",
              label: t("form.limits"),
              forceRender: true,
              children: (
                <div className="ops-cols-2">
                  <Form.Item name="rpm" label={t("form.rpm")}>
                    <InputNumber min={1} style={full} placeholder={t("common.unlimited")} />
                  </Form.Item>
                  <Form.Item name="concurrency" label={t("form.concurrency")}>
                    <InputNumber min={1} style={full} placeholder={t("common.unlimited")} />
                  </Form.Item>
                </div>
              ),
            },
            {
              key: "more",
              label: t("form.paramsAndNetwork"),
              forceRender: true,
              children: (
                <>
                  <div className="ops-cols-2">
                    <Form.Item name="param_style" label={t("market.paramMaps")}>
                      <Select
                        allowClear
                        loading={catalog.isLoading}
                        placeholder={spec ? t("form.vendorDefaultNamed", { name: styles.find((s) => s.code === spec.param_style)?.name ?? spec.param_style }) : t("form.vendorDefault")}
                        options={styles.map((s) => ({ value: s.code, label: s.name }))}
                      />
                    </Form.Item>
                    <Form.Item name="egress" label={t("form.egress")}>
                      <Select
                        options={[
                          { value: "direct", label: t("form.direct") },
                          { value: "proxy", label: t("form.proxy") },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item name="max_output" label={t("form.maxOutput")}>
                      <InputNumber min={1} style={full} placeholder={t("form.maxOutputExample")} />
                    </Form.Item>
                    <Form.Item name="history_thinking" label={t("form.pastThinking")} hidden={!chat} tooltip={t("form.pastThinkingHint")}>
                      <Select
                        options={[
                          { value: "strip", label: t("common.remove") },
                          { value: "keep", label: t("form.keep") },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item name="off_max_effort" label={t("form.effortWhenOff")} hidden={!chat}>
                      <Select allowClear placeholder={t("common.unlimited")} options={effortOptions(catalog.data?.generic)} />
                    </Form.Item>
                  </div>
                  <Form.Item name="params" label={t("form.supportedParams")} hidden={!chat} tooltip={t("form.supportedParamsHint")}>
                    <ParamSpecsEditor generic={catalog.data?.generic ?? []} />
                  </Form.Item>
                </>
              ),
            },
          ]}
        />
      </Form>
    </FormDrawer>
  );
}
