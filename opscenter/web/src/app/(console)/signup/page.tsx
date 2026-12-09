"use client";

/**
 * 自助注册（c4-model/opscenter/design-tenant-signup.html）：来访者在统一登录页自己注册企业，注册人就是企业的首个管理员。
 *
 * - 注册设置：入口开关、注册方案（新企业的标准配置）、限频和每天封顶、保留的企业代码、服务条款链接。改了只影响以后的注册。
 * - 注册记录：每次注册一条（时间、企业、首个管理员账号、来源 IP、状态），可以按 IP 筛，点开去租户页。
 *
 * ★ 归租户模块：看要只读，改要读写。按版本号保存：别人先改过，要刷新后再改。
 * ★ 注册出来的企业和运营开通的一样：停用、延期、关闭都在租户页做；自助注册的不补发临时密码。
 */
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Checkbox, Form, Input, InputNumber, Select, Switch, Table, Tabs, Tag, Tooltip } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorBox, OBSERVER_TIP, PageHead } from "@/components/common";
import { Icon } from "@/components/Icon";
import { type SetupSelection, SetupSwitches, useSetupItems } from "@/components/setup";
import { QuotaEditor } from "@/components/quota";
import { ApiError, UC, api, sys } from "@/lib/api";
import { GB, dateTime } from "@/lib/format";
import { TENANT_MODULE, useAccess, useSystems, withCapability } from "@/lib/session";
import type { AppInfo, Quotas, SignupRecord, SignupSettings, SignupStatus } from "@/lib/types";

export default function SignupPage() {
  const [tab, setTab] = useState("settings");
  return (
    <>
      <PageHead
        title="自助注册"
        sub="来访者在登录页自己注册一个企业，提交即开通，注册人就是企业管理员。不做身份验证：靠入口开关、限频、每天封顶和试用期控制，开出来的企业在租户页照常停用、延期、关闭"
      />
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: "settings", label: "注册设置", children: <SettingsTab /> },
          { key: "records", label: "注册记录", children: <RecordsTab /> },
        ]}
      />
    </>
  );
}

interface SettingsForm {
  enabled: boolean;
  apps: string[];
  apps_for_everyone: boolean;
  max_users: number | null;
  valid_days: number | null;
  checks_per_ip_minute: number;
  submits_per_ip_hour: number;
  signups_per_day: number;
  reserved_codes: string[];
  terms_url: string;
}

function toForm(s: SignupSettings): SettingsForm {
  return {
    enabled: s.enabled,
    apps: s.plan.apps,
    apps_for_everyone: s.plan.apps_for_everyone,
    max_users: s.plan.max_users,
    valid_days: s.plan.valid_days,
    ...s.limits,
    reserved_codes: s.reserved_codes,
    terms_url: s.terms_url ?? "",
  };
}

/** 份额：接口里存储是字节，界面上按 GB 填 */
function quotasIn(q: SignupSettings["plan"]["quotas"]): Record<string, Record<string, number | null>> {
  return Object.fromEntries(
    Object.entries(q).map(([code, v]) => [code, Object.fromEntries(Object.entries(v).map(([k, n]) => [k, n !== null && k === "storage_bytes" ? n / GB : n]))]),
  );
}

function quotasOut(q: Record<string, Record<string, number | null>>): SignupSettings["plan"]["quotas"] {
  return Object.fromEntries(
    Object.entries(q).map(([code, v]) => [code, Object.fromEntries(Object.entries(v).map(([k, n]) => [k, n === null || n === undefined ? null : k === "storage_bytes" ? Math.round(n * GB) : n]))]),
  );
}

function SettingsTab() {
  const acc = useAccess();
  const admin = acc.write(TENANT_MODULE);
  const qc = useQueryClient();
  const { message } = App.useApp();
  const [form] = Form.useForm<SettingsForm>();
  const q = useQuery({ queryKey: ["signup-settings"], queryFn: () => api.get<SignupSettings>("/signup/settings") });
  const { data: systems } = useSystems();
  const capacity = withCapability(systems, "capacity");
  // 应用目录归用户中心模块：没有它的级别时只显示方案里的应用编码
  const apps = useQuery({ queryKey: ["apps"], queryFn: () => sys(UC).get<AppInfo[]>("/apps"), retry: false });
  const defaults = useQuery({
    queryKey: ["quota-defaults", capacity.map((s) => s.code)],
    enabled: capacity.length > 0,
    queryFn: async () => Object.fromEntries(await Promise.all(capacity.map(async (s) => [s.code, (await sys(s.code).get<Quotas>("/quotas")).default] as const))),
  });
  const [custom, setCustom] = useState<Record<string, Record<string, number | null>>>({});
  const setupItems = useSetupItems();
  /** 初始化开关：只存改过默认的项（以后新加的项按它的默认） */
  const [setup, setSetup] = useState<SetupSelection>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const s = q.data;

  useEffect(() => {
    if (!s) return;
    form.setFieldsValue(toForm(s));
    setCustom(quotasIn(s.plan.quotas));
    setSetup(s.plan.setup ?? {});
  }, [s, form]);

  if (q.error) return <ErrorBox error={q.error} />;
  if (!s) return null;

  const optional = (apps.data ?? []).filter((a) => !a.is_builtin && a.code && a.status === "active" && !a.system_only);
  const ucHome = (apps.data ?? []).find((a) => a.code === "usercenter")?.home_url ?? "/uc-ui";
  const signupUrl = `${typeof window === "undefined" ? "" : window.location.origin}${ucHome.replace(/\/+$/, "")}/signup`;

  async function save(v: SettingsForm) {
    setBusy(true);
    setError(null);
    try {
      await api.put<SignupSettings>("/signup/settings", {
        enabled: v.enabled,
        plan: {
          apps: v.apps ?? [],
          apps_for_everyone: v.apps_for_everyone,
          max_users: v.max_users ?? null,
          valid_days: v.valid_days ?? null,
          quotas: quotasOut(custom),
          setup,
        },
        limits: { checks_per_ip_minute: v.checks_per_ip_minute, submits_per_ip_hour: v.submits_per_ip_hour, signups_per_day: v.signups_per_day },
        reserved_codes: v.reserved_codes ?? [],
        terms_url: v.terms_url?.trim() || null,
        version: s!.version,
      });
      message.success("已保存：只影响以后的注册");
      await qc.invalidateQueries({ queryKey: ["signup-settings"] });
    } catch (e) {
      if (e instanceof ApiError && e.code === "VERSION_CONFLICT") {
        message.warning("注册设置已经被别人改过：已刷新成最新的，请再改一次");
        await qc.invalidateQueries({ queryKey: ["signup-settings"] });
      } else setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      {s.enabled ? (
        <Alert
          type="success"
          showIcon
          style={{ marginBottom: 16 }}
          message={
            <>
              入口已打开：登录页显示「注册新企业」，注册页 <span className="ops-mono">{signupUrl}</span>
            </>
          }
        />
      ) : (
        <Alert type="info" showIcon style={{ marginBottom: 16 }} message="入口关着：登录页不显示「注册新企业」，注册接口一律拒绝" />
      )}
      <ErrorBox error={error} />
      <Form<SettingsForm> form={form} layout="vertical" requiredMark={false} disabled={!admin} initialValues={toForm(s)} onFinish={(v) => void save(v)}>
        <Form.Item name="enabled" label="注册入口" valuePropName="checked" extra="是否对外开放注册是运营上的决定；关掉后已经注册的企业不受影响">
          <Switch checkedChildren="开" unCheckedChildren="关" />
        </Form.Item>

        <div className="ops-section">
          注册方案<span className="ops-sub">新企业的标准配置，注册人改不了；模型要企业自己配置（平台不送）</span>
        </div>
        <Form.Item name="apps" label="开通的应用" extra="每个应用登记的「企业管理员」角色会授给注册人（在应用目录的内置角色里设）">
          {optional.length ? (
            <Checkbox.Group style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: 8 }}>
              {optional.map((a) => (
                <Checkbox key={a.code} value={a.code}>
                  {a.icon ?? ""} {a.name}
                </Checkbox>
              ))}
            </Checkbox.Group>
          ) : (
            <Select mode="tags" placeholder="应用编码，如 atlas" />
          )}
        </Form.Item>
        <Form.Item name="apps_for_everyone" valuePropName="checked">
          <Checkbox>开通的应用全员可用（不勾 = 默认无人，由企业管理员自己配范围）</Checkbox>
        </Form.Item>
        <div className="ops-cols-2">
          <Form.Item name="max_users" label="人员名额" extra="不填 = 不限">
            <InputNumber min={1} style={{ width: "100%" }} placeholder="不限" addonAfter="人" />
          </Form.Item>
          <Form.Item name="valid_days" label="试用期" extra="注册后多少天到期；到期后登录不了、没有权限，在租户页延期或去掉到期时间。不填 = 不到期">
            <InputNumber min={1} max={3650} style={{ width: "100%" }} placeholder="不到期" addonAfter="天" />
          </Form.Item>
        </div>
        <div className="ops-subhead">份额</div>
        {capacity.map((sy) => (
          <QuotaEditor
            key={sy.code}
            system={sy}
            defaults={defaults.data?.[sy.code]}
            value={custom[sy.code]}
            onChange={(v) =>
              setCustom((c) => {
                const next = { ...c };
                if (v) next[sy.code] = v;
                else delete next[sy.code];
                return next;
              })
            }
          />
        ))}
        <div className="ops-section" style={{ marginTop: 12 }}>
          初始化<span className="ops-sub">注册出来的企业在各系统里准备好的东西；注册成功页会列出开着的项</span>
        </div>
        <ErrorBox error={setupItems.error} />
        {setupItems.data && (
          <div style={{ marginBottom: 16 }}>
            <SetupSwitches items={setupItems.data.items} unavailable={setupItems.data.unavailable} value={setup} onChange={setSetup} disabled={!admin} />
          </div>
        )}

        <div className="ops-section">
          限频和封顶<span className="ops-sub">没有身份验证，换着 IP 就能绕过限频；每天封顶才是开出来总量的上限</span>
        </div>
        <div className="ops-cols-3">
          <Form.Item name="checks_per_ip_minute" label="查企业代码" rules={[{ required: true, message: "必填" }]}>
            <InputNumber min={1} style={{ width: "100%" }} addonAfter="次 / IP / 分钟" />
          </Form.Item>
          <Form.Item name="submits_per_ip_hour" label="提交注册" rules={[{ required: true, message: "必填" }]}>
            <InputNumber min={1} style={{ width: "100%" }} addonAfter="次 / IP / 小时" />
          </Form.Item>
          <Form.Item name="signups_per_day" label="每天最多注册" rules={[{ required: true, message: "必填" }]} extra="全平台；0 = 暂停（入口开着也不放）">
            <InputNumber min={0} style={{ width: "100%" }} addonAfter="个企业" />
          </Form.Item>
        </div>

        <div className="ops-section">企业代码与条款</div>
        <Form.Item name="reserved_codes" label="保留的企业代码" extra={`不能注册（运营开通不受限）。内置的：${s.builtin_reserved_codes.join("、")}`}>
          <Select mode="tags" tokenSeparators={[",", " ", "，"]} placeholder="输入后回车" />
        </Form.Item>
        <Form.Item name="terms_url" label="服务条款链接" extra="填了注册页就要求勾选「我已阅读并同意服务条款」；站内路径或完整地址">
          <Input placeholder="https://… 或 /terms" />
        </Form.Item>

        <div className="ops-row" style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
          <span className="ops-sub ops-grow">
            {s.updated_by ? `最后由 ${s.updated_by} 修改于 ${dateTime(s.updated_at)}` : "还没有人改过"} · 改了只影响以后的注册
          </span>
          <Tooltip title={admin ? undefined : OBSERVER_TIP}>
            <Button type="primary" htmlType="submit" loading={busy} disabled={!admin}>
              保存
            </Button>
          </Tooltip>
        </div>
      </Form>
    </Card>
  );
}

const STATUS: Record<SignupStatus, { label: string; color: string; tip: string }> = {
  OPENING: { label: "开通中", color: "processing", tip: "企业还没建好（或在确认用户中心有没有建成）" },
  READY: { label: "可以进入", color: "blue", tip: "企业建好了，其余系统还在准备" },
  DONE: { label: "已完成", color: "success", tip: "各系统都建好了" },
  VOID: { label: "作废", color: "default", tip: "确认用户中心没建成，注册人要重新提交" },
};

const PAGE = 50;

function RecordsTab() {
  const router = useRouter();
  const [ip, setIp] = useState("");
  const [filter, setFilter] = useState("");
  const q = useInfiniteQuery({
    queryKey: ["signup-records", filter],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => api.get<SignupRecord[]>("/signup/records", { ip: filter || undefined, before: pageParam, limit: PAGE }),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1]!.created_at : undefined),
  });
  const rows = q.data?.pages.flat() ?? [];
  return (
    <>
      <div className="ops-toolbar">
        <Input.Search
          allowClear
          prefix={<Icon name="search" size={14} />}
          placeholder="按来源 IP 筛"
          style={{ width: 260 }}
          value={ip}
          onChange={(e) => setIp(e.target.value)}
          onSearch={(v) => setFilter(v.trim())}
        />
        <span className="ops-sub">只有平台知道的事：什么时候、从哪里、注册了哪个企业。企业里面的人和数据看不到</span>
      </div>
      <ErrorBox error={q.error} />
      <Table<SignupRecord>
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: filter ? "这个 IP 没有注册过" : "还没有人自助注册" }}
        onRow={(r) => (r.status === "VOID" ? {} : { onClick: () => router.push(`/tenants/${r.tenant_id}`), className: "ops-row-click" })}
        columns={[
          { title: "时间", render: (_, r) => <span className="ops-nw">{dateTime(r.created_at)}</span> },
          {
            title: "企业",
            render: (_, r) => (
              <div>
                <b className="ops-nw">{r.tenant_name}</b>
                <div className="ops-sub ops-mono">{r.tenant_code}</div>
              </div>
            ),
          },
          { title: "首个管理员", render: (_, r) => <span className="ops-mono">{r.admin_account}</span> },
          {
            title: "来源 IP",
            render: (_, r) => (
              <a
                className="ops-mono"
                onClick={(e) => {
                  e.stopPropagation();
                  setIp(r.ip);
                  setFilter(r.ip);
                }}
              >
                {r.ip}
              </a>
            ),
          },
          {
            title: "状态",
            render: (_, r) => (
              <Tooltip title={STATUS[r.status].tip}>
                <Tag color={STATUS[r.status].color}>{STATUS[r.status].label}</Tag>
              </Tooltip>
            ),
          },
        ]}
      />
      {q.hasNextPage && (
        <div style={{ textAlign: "center", marginTop: 12 }}>
          <Button loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
            更多
          </Button>
        </div>
      )}
    </>
  );
}
