"use client";

/**
 * 模型市场（agent-platform/doc/design/model-market-design.html）：平台提供给企业的模型。上游（地址、
 * 密钥）只在这里，企业只看得到模型名和能力；企业的模型管理员从市场添加，标了「开通时默认添加」的，
 * 新开通的企业自动添加。
 *
 *   下架   不再给新企业，已添加的照常用（同技能市场）
 *   停用   所有企业马上不能用：上游出问题、紧急止损
 *   撤回   只收回一个企业的：在租户详情的「模型市场」里
 *
 * ★ 模型是引用不是拷贝：换上游改一处，所有企业马上走新的上游；没有版本，换代用「上架新模型 + 下架旧的」。
 * ★ 模型名全平台唯一：已有企业登记了同名模型时不能上架。
 * ★ 参数要登记：登记了什么，企业的调用方就能传什么；上游是哪家厂商、用哪种写法写成它的字段，
 *   在「上游」里选参数写法（写法本身在「参数写法」页维护）。
 */
import { DataTable, PageHead, useDebounced } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Checkbox, Drawer, Empty, Form, Input, InputNumber, Modal, Radio, Select, Space, Switch, Tag, Tooltip } from "antd";
import { type ReactNode, useState } from "react";

import { ErrorBox, OBSERVER_TIP, errorText } from "@/components/common";
import { Icon } from "@/components/Icon";
import { INTERFACE_LABEL, ParamSpecsEditor } from "@atlas/model-params-ui";

import { LimitModal, MarketStatusTag, interfacesText, limitText } from "@/components/market";
import { sys } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAccess, useSystems, withCapability } from "@/lib/session";
import { allActiveTenantIds, useTenants } from "@/lib/tenants";
import type { MarketLimit, OpsMarketModel, ParamCatalog, ProbeResult } from "@/lib/types";

export default function ModelMarketPage() {
  const { data: systems } = useSystems();
  const market = withCapability(systems, "model_market")[0];
  if (systems && !market)
    return (
      <>
        <PageHead title="模型市场" />
        <Empty description="没有登记模型平台" />
      </>
    );
  return market ? <Market code={market.code} /> : null;
}

interface Provider {
  code: string;
  name: string;
  formats: string[];
  endpoints: Record<string, string>;
  key_optional: boolean;
  overseas: boolean;
  hint: string;
  /** 默认的参数写法 */
  param_style: string;
}

/** 上架、编辑的请求体（模型平台 MarketModelIn） */
interface MarketBody {
  name?: string;
  display_name: string;
  description: string;
  caps: OpsMarketModel["caps"];
  price: { input: number; cache_hit: number; output: number };
  provider: string;
  endpoints: Record<string, string>;
  upstream_model: string;
  /** 不传 = 不改；空串 = 清掉 */
  secret?: string;
  egress: "direct" | "proxy";
  first_content_timeout_s: number | null;
  /** 参数写法；空 = 供应商的默认写法 */
  param_style: string;
  default_adopt: boolean;
  limit: MarketLimit;
}

function bodyOf(m: OpsMarketModel): MarketBody {
  return {
    display_name: m.display_name,
    description: m.description,
    caps: m.caps,
    price: { input: Number(m.price.input ?? 0), cache_hit: Number(m.price.cache_hit ?? 0), output: Number(m.price.output ?? 0) },
    provider: m.upstream.provider,
    endpoints: m.upstream.endpoints,
    upstream_model: m.upstream.upstream_model,
    egress: m.upstream.egress,
    first_content_timeout_s: m.upstream.first_content_timeout_s,
    param_style: m.upstream.param_style,
    default_adopt: m.default_adopt,
    limit: m.limit,
  };
}

const THINKING = [
  { value: "none", label: "不支持" },
  { value: "optional", label: "可开关" },
  { value: "always_on", label: "总是思考" },
];

function capText(m: OpsMarketModel): string {
  const c = m.caps;
  const chat = c.interfaces.includes("chat");
  const parts = [interfacesText(c)];
  if (c.vision) parts.push("看图");
  if (chat && c.tools) parts.push("工具");
  if (chat && c.thinking !== "none") parts.push(c.thinking === "always_on" ? "总是思考" : "思考可开关");
  if (chat) parts.push(c.params.length ? `${c.params.length} 个参数` : "没登记参数");
  if (c.context_window) parts.push(`上下文 ${Math.round(c.context_window / 1000)}k`);
  return parts.join(" · ");
}

function Market({ code }: { code: string }) {
  const ops = sys(code);
  const qc = useQueryClient();
  const { message, modal } = App.useApp();
  const acc = useAccess();
  const admin = acc.write(acc.moduleOf(code));
  const owner = acc.owner(acc.moduleOf(code));
  const key = ["model-market", code];
  const q = useQuery({ queryKey: key, queryFn: () => ops.get<OpsMarketModel[]>("/market/models") });
  const [detail, setDetail] = useState<string | null>(null);
  const [form, setForm] = useState<{ model?: OpsMarketModel } | null>(null);
  const [offering, setOffering] = useState<OpsMarketModel | null>(null);
  const [delisting, setDelisting] = useState<OpsMarketModel | null>(null);
  const [disabling, setDisabling] = useState<OpsMarketModel | null>(null);
  const [limiting, setLimiting] = useState<OpsMarketModel | null>(null);
  const [probe, setProbe] = useState<{ id: string; result?: ProbeResult; busy: boolean } | null>(null);
  const current = q.data?.find((m) => m.id === detail);

  async function act(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      message.success(ok);
      await qc.invalidateQueries({ queryKey: key });
      return true;
    } catch (e) {
      message.error(errorText(e));
      return false;
    }
  }

  const save = (m: OpsMarketModel, patch: Partial<MarketBody>, ok: string) => act(() => ops.put(`/market/models/${m.id}`, { ...bodyOf(m), ...patch }), ok);

  async function runProbe(m: OpsMarketModel) {
    setProbe({ id: m.id, busy: true });
    try {
      const result = await ops.post<ProbeResult>(`/market/models/${m.id}/probe`);
      setProbe({ id: m.id, result, busy: false });
      await qc.invalidateQueries({ queryKey: key });
    } catch (e) {
      message.error(errorText(e));
      setProbe(null);
    }
  }

  const remove = (m: OpsMarketModel) =>
    modal.confirm({
      title: `删除 ${m.display_name}`,
      okText: "删除",
      okButtonProps: { danger: true },
      content: "只有没有企业添加过的模型能删（已经有企业在用的请先下架）。删了之后模型名可以再用",
      onOk: () =>
        act(() => ops.del(`/market/models/${m.id}`), "已删除").then((ok) => {
          if (ok) setDetail(null);
        }),
    });

  const actionsOf = (m: OpsMarketModel) => (
    <Tooltip title={admin ? undefined : OBSERVER_TIP}>
      <Space wrap size={6}>
        <Button size="small" icon={<Icon name="refresh" size={13} />} disabled={!admin} loading={probe?.id === m.id && probe.busy} onClick={() => void runProbe(m)}>
          测试连接
        </Button>
        <Button size="small" icon={<Icon name="pencil" size={13} />} disabled={!admin} onClick={() => setForm({ model: m })}>
          编辑
        </Button>
        {m.status === "listed" && (
          <Button size="small" disabled={!admin} onClick={() => setOffering(m)}>
            提供给已有企业
          </Button>
        )}
        {m.status === "listed" && (
          <Button size="small" disabled={!admin} onClick={() => setDelisting(m)}>
            下架
          </Button>
        )}
        {m.status === "delisted" && (
          <Button size="small" disabled={!admin} onClick={() => void act(() => ops.post(`/market/models/${m.id}/relist`), "已重新上架")}>
            重新上架
          </Button>
        )}
        {m.status === "disabled" ? (
          <Button size="small" disabled={!admin} onClick={() => void act(() => ops.post(`/market/models/${m.id}/enable`), "已恢复：添加了它的企业马上能用")}>
            恢复
          </Button>
        ) : (
          <Button size="small" danger disabled={!admin} onClick={() => setDisabling(m)}>
            停用
          </Button>
        )}
        <Button size="small" danger type="text" disabled={!owner} onClick={() => remove(m)}>
          删除
        </Button>
      </Space>
    </Tooltip>
  );

  return (
    <>
      <PageHead
        title="模型市场"
        sub="平台提供给企业的模型。上游（地址、密钥）只在这里，企业只看得到模型名和能力；企业的模型管理员从市场添加，标了「开通时默认添加」的，新开通的企业自动添加"
        extra={
          <Tooltip title={admin ? undefined : OBSERVER_TIP}>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} onClick={() => setForm({})}>
              上架模型
            </Button>
          </Tooltip>
        }
      />
      <DataTable<OpsMarketModel>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={q.data ?? []}
        empty="还没有上架模型"
        onOpen={(m) => setDetail(m.id)}
        columns={[
          {
            title: "模型",
            render: (_, m) => (
              <div>
                <b>{m.display_name}</b>
                <div className="ops-sub ops-mono">{m.name}</div>
              </div>
            ),
          },
          { title: "能力", render: (_, m) => <span className="ops-muted">{capText(m)}</span> },
          { title: "每个企业的上限", render: (_, m) => limitText(m.limit) },
          {
            title: "开通时默认添加",
            width: 130,
            render: (_, m) => (
              <span onClick={(e) => e.stopPropagation()}>
                {m.status === "listed" ? (
                  <Tooltip title={admin ? undefined : OBSERVER_TIP}>
                    <Switch
                      checked={m.default_adopt}
                      disabled={!admin}
                      onChange={(on) => void save(m, { default_adopt: on }, on ? "新开通的企业会自动添加" : "已取消默认添加")}
                    />
                  </Tooltip>
                ) : (
                  <span className="ops-sub">下架的不能设</span>
                )}
              </span>
            ),
          },
          {
            title: "上游",
            render: (_, m) =>
              m.upstream.check_error ? (
                <Tooltip title={m.upstream.check_error}>
                  <Tag color="error">连不上</Tag>
                </Tooltip>
              ) : m.upstream.checked_at ? (
                <Tag color="success">正常</Tag>
              ) : (
                <span className="ops-muted">没测过</span>
              ),
          },
          { title: "状态", width: 100, render: (_, m) => <MarketStatusTag status={m.status} /> },
        ]}
      />

      <Drawer open={!!current} width={640} onClose={() => setDetail(null)} title={current?.display_name}>
        {current && (
          <>
            <div style={{ marginBottom: 12 }}>{actionsOf(current)}</div>
            {probe?.id === current.id && probe.result && <ProbeBox result={probe.result} />}
            {current.status === "delisted" && (
              <Alert type="info" showIcon style={{ marginBottom: 12 }} message={`已下架${current.delist_reason ? `：${current.delist_reason}` : ""}。已经添加的企业照常能用`} />
            )}
            {current.status === "disabled" && (
              <Alert type="error" showIcon style={{ marginBottom: 12 }} message="已停用：所有企业里它都不能用，调用报「模型已停用」。恢复后马上可用" />
            )}
            <h4>企业看到的</h4>
            <dl className="ops-kv">
              <dt>显示名</dt>
              <dd>{current.display_name}</dd>
              <dt>模型名</dt>
              <dd>
                <span className="ops-mono">{current.name}</span>
                <span className="ops-sub">全平台唯一：企业不能再登记同名模型</span>
              </dd>
              <dt>说明</dt>
              <dd>{current.description || "—"}</dd>
              <dt>能力</dt>
              <dd>{capText(current)}</dd>
            </dl>
            <h4 style={{ marginTop: 16 }}>上游 · 只有运营中心看得到</h4>
            <dl className="ops-kv">
              <dt>供应商</dt>
              <dd>{current.upstream.provider}</dd>
              <dt>地址</dt>
              <dd>
                {Object.entries(current.upstream.endpoints).map(([f, u]) => (
                  <div key={f} className="ops-mono" style={{ fontSize: 12 }}>
                    {f}：{u}
                  </div>
                ))}
              </dd>
              <dt>上游模型名</dt>
              <dd className="ops-mono">{current.upstream.upstream_model}</dd>
              <dt>密钥</dt>
              <dd>{current.upstream.secret_masked ?? "没有"}</dd>
              <dt>出网</dt>
              <dd>{current.upstream.egress === "proxy" ? "经出网代理" : "直连"}</dd>
              <dt>最近检查</dt>
              <dd>
                {current.upstream.checked_at ? dateTime(current.upstream.checked_at) : "没测过"}
                {current.upstream.check_error && <div style={{ color: "var(--danger)" }}>{current.upstream.check_error}</div>}
              </dd>
            </dl>
            <h4 style={{ marginTop: 16 }}>给企业的</h4>
            <dl className="ops-kv">
              <dt>每个企业的上限</dt>
              <dd>
                {limitText(current.limit)}{" "}
                <a onClick={() => admin && setLimiting(current)} style={admin ? undefined : { color: "var(--fg-4)" }}>
                  修改
                </a>
                <div className="ops-sub">某个企业要特殊对待，在租户详情的「模型市场」里单独调</div>
              </dd>
              <dt>开通时默认添加</dt>
              <dd>{current.default_adopt ? "是：以后新开通的企业自动添加" : "否"}</dd>
              <dt>最后修改</dt>
              <dd>{current.updated_by || "—"}</dd>
            </dl>
          </>
        )}
      </Drawer>

      {form && <MarketForm system={code} model={form.model} onClose={() => setForm(null)} onSaved={() => qc.invalidateQueries({ queryKey: key })} />}
      {offering && <OfferModal system={code} model={offering} onClose={() => setOffering(null)} />}
      {delisting && (
        <ReasonModal
          title={`下架 ${delisting.display_name}`}
          warn="已经添加的企业照常能用；市场里不再显示，新企业不会再添加（也不再开通时默认添加）"
          okText="下架"
          onClose={() => setDelisting(null)}
          onOk={(reason) => act(() => ops.post(`/market/models/${delisting.id}/delist`, { reason }), "已下架")}
        />
      )}
      {disabling && (
        <DisableModal model={disabling} onClose={() => setDisabling(null)} onOk={() => act(() => ops.post(`/market/models/${disabling.id}/disable`), "已停用")} />
      )}
      {limiting && (
        <LimitModal
          title={`${limiting.display_name} · 每个企业的上限`}
          value={limiting.limit}
          hint="共用的推理算力有限：按企业限，一个企业占不满。留空 = 不限"
          onSave={(limit) => save(limiting, { limit }, "上限已保存")}
          onClose={() => setLimiting(null)}
        />
      )}
    </>
  );
}

function ProbeBox({ result }: { result: ProbeResult }) {
  return (
    <Alert
      type={result.ok ? "success" : "error"}
      showIcon
      style={{ marginBottom: 12 }}
      message={result.ok ? "测试连接：正常" : "测试连接：有问题"}
      description={
        <div>
          {result.steps.map((s) => (
            <div key={s.name}>
              {s.ok ? "✓" : "✗"} {s.name}
              {s.message ? `：${s.message}` : ""}
            </div>
          ))}
        </div>
      }
    />
  );
}

function ReasonModal({ title, warn, okText, onClose, onOk }: { title: string; warn: string; okText: string; onClose: () => void; onOk: (reason: string) => Promise<boolean> }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={title}
      okText={okText}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={async () => {
        setBusy(true);
        if (await onOk(reason.trim())) onClose();
        setBusy(false);
      }}
    >
      <Alert type="warning" showIcon style={{ marginBottom: 14 }} message={warn} />
      <div className="ops-sub" style={{ marginBottom: 6 }}>
        原因（企业在模型详情里能看到）
      </div>
      <Input placeholder="如 已由 Qwen4 35B-A3B 替代" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />
    </Modal>
  );
}

function DisableModal({ model: m, onClose, onOk }: { model: OpsMarketModel; onClose: () => void; onOk: () => Promise<boolean> }) {
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={`停用 ${m.display_name}`}
      okText="停用"
      okButtonProps={{ danger: true, disabled: typed !== m.name }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={async () => {
        setBusy(true);
        if (await onOk()) onClose();
        setBusy(false);
      }}
    >
      <Alert
        type="error"
        showIcon
        style={{ marginBottom: 14 }}
        message="所有企业马上不能用：添加了它的企业里它都显示不可用，正在用它的智能体会报「模型已停用」。用于上游出问题、要紧急止损；只是不想给新企业，用「下架」"
      />
      <div className="ops-sub" style={{ marginBottom: 6 }}>
        输入模型名 <b className="ops-mono">{m.name}</b> 确认
      </div>
      <Input placeholder={m.name} value={typed} onChange={(e) => setTyped(e.target.value.trim())} />
    </Modal>
  );
}

function OfferModal({ system, model: m, onClose }: { system: string; model: OpsMarketModel; onClose: () => void }) {
  const { message } = App.useApp();
  const [typed, setTyped] = useState("");
  const kw = useDebounced(typed.trim(), 300);
  const tenants = useTenants({ q: kw, state: "active", limit: 50 });
  const total = tenants.data?.counts.active ?? 0;
  const [mode, setMode] = useState<"all" | "some">("some");
  const [picked, setPicked] = useState<{ value: string; label: ReactNode }[]>([]);
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      title={`把 ${m.display_name} 提供给已有企业`}
      okText="提供"
      okButtonProps={{ disabled: mode === "all" ? !total : !picked.length }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={async () => {
        setBusy(true);
        try {
          const chosen = mode === "all" ? await allActiveTenantIds() : picked.map((p) => p.value);
          const out = await sys(system).post<{ added: number; skipped: number }>(`/market/models/${m.id}/offer`, { tenants: chosen });
          message.success(`添加到 ${out.added} 个企业${out.skipped ? `（${out.skipped} 个已经有了）` : ""}`);
          onClose();
        } catch (e) {
          message.error(errorText(e));
        } finally {
          setBusy(false);
        }
      }}
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 14 }}
        message="「开通时默认添加」只管以后开通的企业。已经开通、还没有它的企业，在这里一次性添加（效果和企业自己从市场添加一样，全员可选）"
      />
      <Radio.Group value={mode} onChange={(e) => setMode(e.target.value as "all" | "some")} style={{ marginBottom: 12 }}>
        <Radio value="some">选几个企业</Radio>
        <Radio value="all">全部正常的企业（{total} 个）</Radio>
      </Radio.Group>
      {mode === "some" && (
        <Select
          mode="multiple"
          labelInValue
          style={{ width: "100%" }}
          placeholder="搜索企业名称或企业代码"
          loading={tenants.isFetching}
          value={picked}
          onChange={setPicked}
          filterOption={false}
          onSearch={setTyped}
          options={(tenants.data?.data ?? []).map((t) => ({ value: t.id, label: `${t.name}（${t.code}）` }))}
        />
      )}
    </Modal>
  );
}

interface FormValues {
  name: string;
  display_name: string;
  interfaces: OpsMarketModel["caps"]["interfaces"];
  description: string;
  context_window: number | null;
  max_output: number | null;
  vision: boolean;
  tools: boolean;
  thinking: OpsMarketModel["caps"]["thinking"];
  params: OpsMarketModel["caps"]["params"];
  history_thinking: OpsMarketModel["caps"]["history_thinking"];
  off_max_effort: string | null;
  param_style: string | undefined;
  price_input: number;
  price_output: number;
  price_cache_hit: number;
  provider: string;
  format: string;
  endpoint: string;
  upstream_model: string;
  secret: string;
  egress: "direct" | "proxy";
  rpm: number | null;
  concurrency: number | null;
  default_adopt: boolean;
}

function MarketForm({ system, model: m, onClose, onSaved }: { system: string; model?: OpsMarketModel; onClose: () => void; onSaved: () => Promise<unknown> }) {
  const ops = sys(system);
  const [form] = Form.useForm<FormValues>();
  const providers = useQuery({ queryKey: ["market-providers", system], queryFn: () => ops.get<Provider[]>("/market/providers"), staleTime: 600_000 });
  const catalog = useQuery({ queryKey: ["param-catalog", system], queryFn: () => ops.get<ParamCatalog>("/param-catalog"), staleTime: 60_000 });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [probe, setProbe] = useState<ProbeResult | null>(null);
  const [probing, setProbing] = useState(false);
  const provider = Form.useWatch("provider", form);
  const interfaces = (Form.useWatch("interfaces", form) as FormValues["interfaces"] | undefined) ?? m?.caps.interfaces ?? ["chat"];
  const chat = interfaces.includes("chat");
  const spec = providers.data?.find((p) => p.code === provider);
  const [firstFormat, firstUrl] = Object.entries(m?.upstream.endpoints ?? {})[0] ?? [];

  const initial: Partial<FormValues> = m
    ? {
        name: m.name,
        display_name: m.display_name,
        interfaces: m.caps.interfaces,
        description: m.description,
        context_window: m.caps.context_window,
        max_output: m.caps.max_output,
        vision: m.caps.vision,
        tools: m.caps.tools,
        thinking: m.caps.thinking,
        params: m.caps.params,
        history_thinking: m.caps.history_thinking,
        off_max_effort: m.caps.off_max_effort,
        param_style: m.upstream.param_style,
        price_input: Number(m.price.input ?? 0),
        price_output: Number(m.price.output ?? 0),
        price_cache_hit: Number(m.price.cache_hit ?? 0),
        provider: m.upstream.provider,
        format: firstFormat,
        endpoint: firstUrl,
        upstream_model: m.upstream.upstream_model,
        egress: m.upstream.egress,
        rpm: m.limit.rpm,
        concurrency: m.limit.concurrency,
        default_adopt: m.default_adopt,
      }
    : {
        interfaces: ["chat"],
        thinking: "none",
        tools: true,
        vision: false,
        params: [],
        history_thinking: "strip",
        off_max_effort: null,
        egress: "direct",
        price_input: 0,
        price_output: 0,
        price_cache_hit: 0,
        rpm: 20,
        concurrency: 2,
        default_adopt: false,
      };

  function body(v: FormValues): MarketBody {
    return {
      ...(m ? {} : { name: v.name.trim() }),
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
        history_thinking: v.history_thinking ?? "strip",
        off_max_effort: v.off_max_effort ?? null,
      },
      price: { input: v.price_input ?? 0, cache_hit: v.price_cache_hit ?? 0, output: v.price_output ?? 0 },
      provider: v.provider,
      endpoints: v.format ? { [v.format]: (v.endpoint ?? "").trim() } : {},
      upstream_model: v.upstream_model.trim(),
      // 编辑时留空 = 不改
      ...(v.secret ? { secret: v.secret } : m ? {} : { secret: "" }),
      egress: v.egress,
      first_content_timeout_s: m?.upstream.first_content_timeout_s ?? null,
      param_style: v.param_style ?? "",
      default_adopt: !!v.default_adopt,
      limit: { rpm: v.rpm || null, concurrency: v.concurrency || null },
    };
  }

  async function submit(v: FormValues) {
    setBusy(true);
    setError(null);
    try {
      if (m) await ops.put(`/market/models/${m.id}`, body(v));
      else await ops.post("/market/models", body(v));
      await onSaved();
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  async function testDraft() {
    try {
      const v = await form.validateFields();
      setProbing(true);
      setProbe(await ops.post<ProbeResult>("/market/models/probe", { ...body(v), name: v.name?.trim() || m?.name || "probe" }));
    } catch (e) {
      if (e instanceof Error) setError(e);
    } finally {
      setProbing(false);
    }
  }

  return (
    <Modal
      open
      width={760}
      title={m ? `编辑 ${m.display_name}` : "上架模型"}
      okText={m ? "保存" : "上架"}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => form.submit()}
      maskClosable={false}
    >
      <ErrorBox error={error} />
      <Form<FormValues> form={form} layout="vertical" requiredMark={false} initialValues={initial} onFinish={submit}>
        <div className="ops-section">企业看到的</div>
        <div className="ops-cols-2">
          <Form.Item name="display_name" label="显示名" rules={[{ required: true, message: "请输入显示名" }]}>
            <Input placeholder="如 Qwen4 35B-A3B" maxLength={100} />
          </Form.Item>
          <Form.Item
            name="name"
            label="模型名"
            extra="调用时传的名字；全平台唯一，上架后不能改。已有企业登记了同名模型时不能上架"
            rules={[{ required: !m, pattern: /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/, message: "字母、数字和 . _ : / -" }]}
          >
            <Input placeholder="如 qwen4-35b-a3b" disabled={!!m} className="ops-mono" />
          </Form.Item>
        </div>
        <Form.Item name="description" label="说明">
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
        <div className="ops-cols-3">
          <Form.Item name="interfaces" label="支持的接口" rules={[{ type: "array", min: 1, message: "至少勾一个" }]}>
            <Checkbox.Group options={(["chat", "embedding", "rerank"] as const).map((i) => ({ value: i, label: INTERFACE_LABEL[i] }))} />
          </Form.Item>
          <Form.Item name="context_window" label="上下文（token）">
            <InputNumber min={1} style={{ width: "100%" }} placeholder="如 131072" />
          </Form.Item>
          <Form.Item name="max_output" label="最大输出（token）">
            <InputNumber min={1} style={{ width: "100%" }} placeholder="如 32768" />
          </Form.Item>
        </div>
        <div className="ops-row" style={{ gap: 16, marginBottom: 8 }}>
          <Form.Item name="vision" valuePropName="checked" noStyle>
            <Checkbox>能看图</Checkbox>
          </Form.Item>
          <Form.Item name="tools" valuePropName="checked" noStyle>
            <Checkbox>能调工具</Checkbox>
          </Form.Item>
          <span className="ops-sub">思考</span>
          <Form.Item name="thinking" noStyle>
            <Select style={{ width: 140 }} options={THINKING} />
          </Form.Item>
        </div>
        <div className="ops-sub" style={{ marginBottom: 12 }}>
          能力要和上游真实一致：网关按这里承诺的能力把关（比如给不能看图的模型发图片直接拒绝）
        </div>
        {chat && (
          <>
            <div className="ops-sub" style={{ marginBottom: 6 }}>
              参数：登记了什么，企业的调用方就能传什么；没登记的网关去掉。照上游的文档登记（比如有的模型不收温度、思考关不掉）
            </div>
            <Form.Item name="params" style={{ marginBottom: 12 }}>
              <ParamSpecsEditor generic={catalog.data?.generic ?? []} />
            </Form.Item>
            <div className="ops-cols-2">
              <Form.Item name="history_thinking" label="历史里的思考块" extra="同一个上游模型产生的思考块：有的上游要原样带回，有的不收">
                <Radio.Group
                  optionType="button"
                  options={[
                    { value: "keep", label: "带回" },
                    { value: "strip", label: "去掉" },
                  ]}
                />
              </Form.Item>
              <Form.Item name="off_max_effort" label="关闭思考时力度最高">
                <Select allowClear placeholder="不限" options={["low", "medium", "high", "xhigh", "max"].map((e) => ({ value: e, label: e }))} />
              </Form.Item>
            </div>
          </>
        )}
        <div className="ops-cols-3">
          <Form.Item name="price_input" label="输入价（元 / 百万 token）">
            <InputNumber min={0} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="price_output" label="输出价">
            <InputNumber min={0} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="price_cache_hit" label="缓存命中价">
            <InputNumber min={0} style={{ width: "100%" }} />
          </Form.Item>
        </div>

        <div className="ops-section">
          上游<span className="ops-sub">企业看不到</span>
        </div>
        <div className="ops-cols-3">
          <Form.Item name="provider" label="供应商" rules={[{ required: true, message: "请选供应商" }]}>
            <Select
              loading={providers.isLoading}
              options={(providers.data ?? []).map((p) => ({ value: p.code, label: p.name }))}
              onChange={(code: string) => {
                const p = providers.data?.find((x) => x.code === code);
                const f = p?.formats[0];
                form.setFieldsValue({ format: f, endpoint: f ? p?.endpoints[f] : "", egress: p?.overseas ? "proxy" : "direct" });
              }}
            />
          </Form.Item>
          <Form.Item name="format" label="接口格式">
            <Select options={(spec?.formats ?? (firstFormat ? [firstFormat] : [])).map((f) => ({ value: f, label: f }))} />
          </Form.Item>
          <Form.Item name="param_style" label="参数写法" extra="通用参数写成这家厂商的哪个字段；不选 = 供应商的默认写法">
            <Select
              allowClear
              loading={catalog.isLoading}
              placeholder={spec ? `默认（${catalog.data?.styles.find((st) => st.code === spec.param_style)?.name ?? spec.param_style}）` : "默认"}
              options={(catalog.data?.styles ?? []).map((st) => ({ value: st.code, label: st.name }))}
            />
          </Form.Item>
          <Form.Item name="egress" label="出网">
            <Select
              options={[
                { value: "direct", label: "直连" },
                { value: "proxy", label: "经出网代理" },
              ]}
            />
          </Form.Item>
        </div>
        {spec?.hint && <div className="ops-sub" style={{ marginBottom: 8 }}>{spec.hint}</div>}
        <Form.Item name="endpoint" label="地址">
          <Input placeholder="https://…" className="ops-mono" />
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="upstream_model" label="上游模型名" rules={[{ required: true, message: "请输入上游模型名" }]}>
            <Input className="ops-mono" />
          </Form.Item>
          <Form.Item
            name="secret"
            label="密钥"
            extra="交给密钥管理加密保存；界面只显示末 4 位"
            rules={[{ required: !m && !spec?.key_optional, message: "请输入密钥" }]}
          >
            <Input.Password placeholder={m?.upstream.secret_masked ? `已保存（${m.upstream.secret_masked}），不改留空` : "上游的 API Key；自部署没有可以不填"} autoComplete="new-password" />
          </Form.Item>
        </div>
        <Space style={{ marginBottom: 12 }}>
          <Button icon={<Icon name="refresh" size={13} />} loading={probing} onClick={() => void testDraft()}>
            测试连接
          </Button>
          {m && <span className="ops-sub">编辑时要重新填密钥才能在这里测；没改上游的，保存后在详情里「测试连接」</span>}
        </Space>
        {probe && <ProbeBox result={probe} />}

        <div className="ops-section">给企业的</div>
        <div className="ops-cols-2">
          <Form.Item name="rpm" label="每个企业每分钟最多" extra="留空 = 不限">
            <InputNumber min={1} style={{ width: "100%" }} addonAfter="次" />
          </Form.Item>
          <Form.Item name="concurrency" label="每个企业同时最多" extra="共用的推理算力有限：按企业限，一个企业占不满">
            <InputNumber min={1} style={{ width: "100%" }} addonAfter="个请求" />
          </Form.Item>
        </div>
        <Form.Item name="default_adopt" valuePropName="checked" style={{ marginBottom: 0 }}>
          <Checkbox>开通时默认添加：以后新开通的企业（运营开通、自助注册）自动添加；已经开通的企业不受影响</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}
