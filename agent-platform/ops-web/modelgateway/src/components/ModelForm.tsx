"use client";

import { effortOptions, INTERFACE_LABEL, ParamSpecsEditor, THINKING_OPTIONS } from "@atlas/model-params-ui";
import { ErrorBox, FormDrawer } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Collapse, Form, Input, InputNumber, Select } from "antd";
import { useState } from "react";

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
      message.success(m ? "已保存" : "已上架");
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
    <FormDrawer title={m ? "编辑模型" : "上架模型"} width={720} okText={m ? "保存" : "上架"} busy={busy} onClose={onClose} onSubmit={() => form.submit()}>
      <ErrorBox error={error ?? providers.error} />
      <Form<FormValues>
        form={form}
        layout="vertical"
        initialValues={m ? valuesOf(m) : BLANK}
        scrollToFirstError
        onFinish={(v) => void submit(v)}
      >
        <div className="ops-section">上游服务</div>
        <div className="ops-cols-2">
          <Form.Item name="provider" label="供应商" rules={[{ required: true, message: "请选择供应商" }]}>
            <Select
              showSearch
              optionFilterProp="label"
              loading={providers.isLoading}
              placeholder="选择供应商"
              options={(providers.data ?? []).map((p) => ({ value: p.code, label: p.name }))}
              onChange={pickProvider}
            />
          </Form.Item>
          <Form.Item name="upstream_model" label="上游模型" rules={[{ required: true, whitespace: true, message: "请输入上游模型" }]}>
            <Input className="ops-mono" placeholder="例如：qwen4-35b" />
          </Form.Item>
        </div>
        <div className="ops-cols-endpoint">
          <Form.Item name="format" label="接口格式">
            <Select
              options={formats.map((f) => ({ value: f, label: f }))}
              onChange={(f: string) => spec && form.setFieldValue("endpoint", (spec.endpoints as Record<string, string>)[f])}
            />
          </Form.Item>
          <Form.Item name="endpoint" label="接口地址" rules={[{ required: spec?.needs_endpoint, message: "请输入接口地址" }]}>
            <Input className="ops-mono" placeholder="https://" />
          </Form.Item>
        </div>
        <Form.Item label="API Key" required={!m && !spec?.key_optional}>
          <div className="ops-row">
            <Form.Item name="secret" noStyle rules={[{ required: !m && !spec?.key_optional, message: "请输入 API Key" }]}>
              <Input.Password autoComplete="new-password" placeholder={m?.upstream.secret_masked ? `${m.upstream.secret_masked}，留空则不修改` : spec?.key_optional ? "选填" : ""} />
            </Form.Item>
            <Button loading={probing} disabled={needsKey} title={needsKey ? "请重新输入 API Key 后测试" : undefined} onClick={() => void test()}>
              测试连接
            </Button>
          </div>
        </Form.Item>
        {probe && <ProbeAlert result={probe} />}

        <div className="ops-section">模型信息</div>
        <div className="ops-cols-2">
          <Form.Item name="display_name" label="显示名称" rules={[{ required: true, whitespace: true, message: "请输入显示名称" }]}>
            <Input maxLength={100} placeholder="例如：Qwen4 35B" />
          </Form.Item>
          <Form.Item
            name="name"
            label="模型 ID"
            tooltip="企业调用时使用，上架后不可修改"
            rules={[{ required: !m, pattern: /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/, message: "仅支持字母、数字和 . _ : / -" }]}
          >
            <Input className="ops-mono" disabled={!!m} placeholder="例如：qwen4-35b" />
          </Form.Item>
          <Form.Item name="interfaces" label="类型" rules={[{ required: true, message: "请选择类型" }]}>
            <Select mode="multiple" options={TYPES} />
          </Form.Item>
          <Form.Item name="context_window" label="上下文长度">
            <InputNumber min={1} style={full} placeholder="例如：131072" />
          </Form.Item>
        </div>
        {chat && (
          <div className="ops-cols-2">
            <Form.Item label="能力">
              <Form.Item name="tools" valuePropName="checked" noStyle>
                <Checkbox>工具调用</Checkbox>
              </Form.Item>
              <Form.Item name="vision" valuePropName="checked" noStyle>
                <Checkbox>图片理解</Checkbox>
              </Form.Item>
            </Form.Item>
            <Form.Item name="thinking" label="深度思考">
              <Select options={THINKING_OPTIONS} />
            </Form.Item>
          </div>
        )}
        <Form.Item name="description" label="描述">
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>

        <Collapse
          ghost
          items={[
            {
              key: "price",
              label: "价格（元 / 百万 token）",
              forceRender: true,
              children: (
                <div className="ops-cols-3">
                  <Form.Item name="price_input" label="输入">
                    <InputNumber min={0} style={full} placeholder="0" />
                  </Form.Item>
                  <Form.Item name="price_output" label="输出">
                    <InputNumber min={0} style={full} placeholder="0" />
                  </Form.Item>
                  <Form.Item name="price_cache_hit" label="缓存命中">
                    <InputNumber min={0} style={full} placeholder="0" />
                  </Form.Item>
                </div>
              ),
            },
            {
              key: "limit",
              label: "调用限制",
              forceRender: true,
              children: (
                <div className="ops-cols-2">
                  <Form.Item name="rpm" label="单企业每分钟请求数">
                    <InputNumber min={1} style={full} placeholder="不限" />
                  </Form.Item>
                  <Form.Item name="concurrency" label="单企业并发请求数">
                    <InputNumber min={1} style={full} placeholder="不限" />
                  </Form.Item>
                </div>
              ),
            },
            {
              key: "more",
              label: "参数与网络",
              forceRender: true,
              children: (
                <>
                  <div className="ops-cols-2">
                    <Form.Item name="param_style" label="参数映射">
                      <Select
                        allowClear
                        loading={catalog.isLoading}
                        placeholder={spec ? `供应商默认（${styles.find((s) => s.code === spec.param_style)?.name ?? spec.param_style}）` : "供应商默认"}
                        options={styles.map((s) => ({ value: s.code, label: s.name }))}
                      />
                    </Form.Item>
                    <Form.Item name="egress" label="网络出口">
                      <Select
                        options={[
                          { value: "direct", label: "直连" },
                          { value: "proxy", label: "代理" },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item name="max_output" label="最大输出长度">
                      <InputNumber min={1} style={full} placeholder="例如：32768" />
                    </Form.Item>
                    <Form.Item name="history_thinking" label="历史思考内容" hidden={!chat} tooltip="多轮对话时，是否将之前的思考内容传给上游">
                      <Select
                        options={[
                          { value: "strip", label: "移除" },
                          { value: "keep", label: "保留" },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item name="off_max_effort" label="关闭思考时的最高推理强度" hidden={!chat}>
                      <Select allowClear placeholder="不限" options={effortOptions(catalog.data?.generic)} />
                    </Form.Item>
                  </div>
                  <Form.Item name="params" label="支持的参数" hidden={!chat} tooltip="企业调用时，未勾选的参数不会传给上游">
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
