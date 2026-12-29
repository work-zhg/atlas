"use client";

import { DataTable, EmptyState, errorText, Icon, PageHead, RowActions } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { Alert, App as AntdApp, Button, Form, Input, InputNumber, Modal, Radio, Select, Space, Tag } from "antd";
import { useState, type ReactNode } from "react";

import { t } from "@/i18n";
import {
  MG_HEALTH,
  type MgAccount,
  type MgAccountIn,
  type MgProbe,
  type MgProvider,
  useMgAccountActions,
  useMgAccounts,
  useMgProviders,
} from "@/api/model-gateway";
import { PageFrame } from "@/components/PageFrame";
import styles from "@/features/catalog/catalog.module.css";
import { toMinute } from "@/lib/time";
import { MgGate } from "./ModelsPage";
import { money } from "./shared";

const FORMAT: Record<string, string> = { anthropic: t("format.anthropic"), openai: t("format.openai"), google: t("format.gemini") };
const ISSUE: Record<string, string> = { auth_failed: t("account.keyInvalid"), no_balance: t("account.noBalance") };

export function AccountsPage() {
  return (
    <MgGate>
      {(me) =>
        me.can_manage ? (
          <Accounts />
        ) : (
          <PageFrame head={<PageHead title={t("common.accounts")} />}>
            <EmptyState>{t("account.adminOnly")}</EmptyState>
          </PageFrame>
        )
      }
    </MgGate>
  );
}

function Accounts() {
  const { modal, message } = AntdApp.useApp();
  const accountsQ = useMgAccounts();
  const providersQ = useMgProviders();
  const { toggle, remove, test } = useMgAccountActions();
  const [form, setForm] = useState<{ account?: MgAccount }>();
  const [probe, setProbe] = useState<{ account: MgAccount; result?: MgProbe; error?: ReactNode }>();
  const accounts = accountsQ.data ?? [];
  const providers = providersQ.data ?? [];
  const bad = accounts.filter((a) => a.enabled && (a.status === "abnormal" || a.low_balance));

  const runTest = (a: MgAccount) => {
    setProbe({ account: a });
    test.mutate(
      { id: a.id },
      { onSuccess: (result) => setProbe({ account: a, result }), onError: (e) => setProbe({ account: a, error: errorText(e) }) },
    );
  };
  const confirmDelete = (a: MgAccount) =>
    a.routes
      ? modal.info({ title: t("account.inUse", { name: a.name, count: a.routes }), content: t("account.inUseHint") })
      : modal.confirm({
          title: t("account.confirmDelete", { name: a.name }),
          okText: t("common.delete"),
          okButtonProps: { danger: true },
          content: t("account.deleteWarning"),
          onOk: () => remove.mutateAsync(a.id).then(() => message.success(t("common.deleted")), (e: Error) => message.error(errorText(e))),
        });
  const setEnabled = (a: MgAccount, enabled: boolean) =>
    enabled
      ? toggle.mutate({ id: a.id, enabled }, { onSuccess: () => message.success(t("common.enabled")), onError: (e) => message.error(errorText(e)) })
      : modal.confirm({
          title: t("account.confirmDisable", { name: a.name }),
          okText: t("common.disable"),
          content: t("account.disableWarning", { count: a.routes }),
          onOk: () =>
            toggle.mutateAsync({ id: a.id, enabled }).then(() => message.success(t("common.disabled")), (e: Error) => message.error(errorText(e))),
        });

  return (
    <PageFrame
      head={
        <PageHead
          title={t("common.accounts")}
          sub={t("account.intro")}
          extra={
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setForm({})}>
              {t("account.register")}
            </Button>
          }
        />
      }
    >
      {bad.length > 0 && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={clauses(bad.map((a) => t("account.problem", { name: a.name, problem: a.status === "abnormal" ? t("account.issueHint", { issue: ISSUE[a.issue?.kind ?? ""] ?? t("common.abnormal") }) : t("account.lowBalance", { balance: money(a.balance) }) })))}
        />
      )}
      <DataTable<MgAccount>
        rowKey="id"
        loading={accountsQ.isPending}
        error={accountsQ.error}
        onRetry={() => void accountsQ.refetch()}
        dataSource={accounts}
        empty={t("account.empty")}
        columns={[
          {
            title: t("common.account"),
            render: (_, a) => (
              <div>
                <b>{a.name}</b> <Tag>{a.provider_name}</Tag>
                <div className={styles.desc2}>
                  {Object.keys(a.endpoints).map((f) => FORMAT[f] ?? f).join(" · ")}
                  {a.egress === "proxy" && t("account.viaProxy")}
                  {a.secret_masked && <span style={{ fontFamily: "var(--mono)" }}> · {a.secret_masked}</span>}
                </div>
              </div>
            ),
          },
          { title: t("account.routes"), width: 70, render: (_, a) => a.routes },
          { title: t("common.status"), width: 200, render: (_, a) => <HealthCell account={a} /> },
          {
            title: t("account.balance"),
            width: 130,
            render: (_, a) =>
              a.balance == null ? (
                <span className={styles.muted}>—</span>
              ) : (
                <div>
                  <span style={{ color: a.low_balance ? "var(--danger)" : undefined }}>{money(a.balance)}</span>
                  <div className={styles.desc2}>{toMinute(a.balance_at)}</div>
                </div>
              ),
          },
          {
            title: t("account.lastChecked"),
            width: 170,
            render: (_, a) => (
              <div>
                {toMinute(a.checked_at)}
                {a.check_error && (
                  <div className={styles.desc2} style={{ color: "var(--danger)" }} title={a.check_error}>
                    {a.check_error.slice(0, 40)}
                  </div>
                )}
              </div>
            ),
          },
          {
            title: t("common.actions"),
            width: 160,
            render: (_, a) => (
              <RowActions
                items={[
                  {
                    key: "test",
                    label: t("common.testConnection"),
                    primary: true,
                    loading: test.isPending && test.variables?.id === a.id,
                    onClick: () => runTest(a),
                  },
                  { key: "edit", label: t("common.edit"), primary: true, onClick: () => setForm({ account: a }) },
                  a.enabled
                    ? { key: "disable", label: t("common.disable"), danger: true, onClick: () => setEnabled(a, false) }
                    : { key: "enable", label: t("common.enable"), onClick: () => setEnabled(a, true) },
                  { key: "delete", label: t("common.delete"), danger: true, onClick: () => confirmDelete(a) },
                ]}
              />
            ),
          },
        ]}
      />
      {form && <AccountFormModal account={form.account} providers={providers} onClose={() => setForm(undefined)} />}
      {probe && (
        <Modal open title={t("account.testTitle", { name: probe.account.name })} footer={null} onCancel={() => setProbe(undefined)}>
          {probe.error ? (
            <Alert type="error" showIcon message={probe.error} />
          ) : probe.result ? (
            <ProbeResult result={probe.result} />
          ) : (
            <p className={styles.muted}>{t("account.testing")}</p>
          )}
        </Modal>
      )}
    </PageFrame>
  );
}

function HealthCell({ account: a }: { account: MgAccount }) {
  const h = MG_HEALTH[a.status];
  return (
    <div>
      <Tag color={h.color}>{h.label}</Tag>
      {a.status === "abnormal" && a.issue && (
        <div className={styles.desc2} title={a.issue.message}>
          {t("account.issueSince", { issue: ISSUE[a.issue.kind] ?? a.issue.kind, since: toMinute(a.issue.since) })}
        </div>
      )}
      {a.status === "cooling" && <div className={styles.desc2}>{t("account.cooling", { count: a.cooling_routes })}</div>}
    </div>
  );
}

function ProbeResult({ result: r }: { result: MgProbe }) {
  return (
    <>
      <Alert
        type={r.ok ? "success" : "error"}
        showIcon
        style={{ marginBottom: 12 }}
        message={r.ok ? t("account.testOk") : t("account.testFailed")}
      />
      {r.steps.map((s) => (
        <div key={s.name} className={styles.kv}>
          <span>
            <span style={{ color: s.ok ? "var(--success)" : "var(--danger)" }}>{s.ok ? "✓" : "✗"}</span> {s.name}
          </span>
          <span>{s.message || "—"}</span>
        </div>
      ))}
      {r.upstream_models && r.upstream_models.length > 0 && (
        <>
          <div className={styles.secTitle}>{t("account.vendorModels", { count: r.upstream_models.length })}</div>
          <div style={{ maxHeight: 160, overflowY: "auto" }}>
            {r.upstream_models.map((m) => (
              <Tag key={m} style={{ fontFamily: "var(--mono)", marginBottom: 4 }}>
                {m}
              </Tag>
            ))}
          </div>
        </>
      )}
    </>
  );
}

interface AccountValues {
  name: string;
  provider: string;
  endpoints: Record<string, string>;
  secret?: string;
  egress: "direct" | "proxy";
  first_content_timeout_s?: number | null;
  balance_alert?: number | null;
  remark?: string;
  upstream_model?: string;
}

function AccountFormModal({ account: a, providers, onClose }: { account?: MgAccount; providers: MgProvider[]; onClose: () => void }) {
  const { message } = AntdApp.useApp();
  const [form] = Form.useForm<AccountValues>();
  const { save, test, testDraft } = useMgAccountActions();
  const [probe, setProbe] = useState<{ result?: MgProbe; error?: ReactNode }>();
  const providerCode = Form.useWatch("provider", form) ?? a?.provider;
  const provider = providers.find((p) => p.code === providerCode);
  const isNew = !a;

  const pickProvider = (code: string) => {
    const p = providers.find((x) => x.code === code);
    if (!p) return;
    form.setFieldValue("endpoints", { ...p.endpoints });
    form.setFieldValue("egress", p.overseas ? "proxy" : "direct");
    if (!form.getFieldValue("name")) form.setFieldValue("name", p.name);
    setProbe(undefined);
  };

  const body = (v: AccountValues): MgAccountIn => ({
    name: v.name.trim(),
    provider: v.provider,
    endpoints: Object.fromEntries(Object.entries(v.endpoints ?? {}).filter(([, url]) => url?.trim())),
    secret: v.secret?.trim() || null,
    egress: v.egress,
    first_content_timeout_s: v.first_content_timeout_s ?? null,
    balance_alert: v.balance_alert ?? null,
    remark: v.remark?.trim() ?? "",
    enabled: a?.enabled ?? true,
  });

  const runTest = async () => {
    const v = await form.validateFields();
    const upstream = v.upstream_model?.trim() || undefined;
    const done = { onSuccess: (result: MgProbe) => setProbe({ result }), onError: (e: Error) => setProbe({ error: errorText(e) }) };
    setProbe({});
    if (a && !v.secret?.trim()) test.mutate({ id: a.id, upstream_model: upstream }, done);
    else testDraft.mutate({ ...body(v), upstream_model: upstream }, done);
  };

  const submit = async () => {
    const v = await form.validateFields();
    save.mutate(
      { id: a?.id, body: body(v) },
      {
        onSuccess: () => {
          message.success(isNew ? t("account.registered", { name: v.name.trim() }) : t("common.saved"));
          onClose();
        },
        onError: (e) => message.error(errorText(e)),
      },
    );
  };

  return (
    <Modal
      open
      width={680}
      title={isNew ? t("account.register") : t("account.editTitle", { name: a.name })}
      okText={isNew ? t("account.registerOk") : t("common.save")}
      okButtonProps={{ loading: save.isPending }}
      onCancel={onClose}
      onOk={submit}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        requiredMark
        initialValues={
          a
            ? {
                name: a.name,
                provider: a.provider,
                endpoints: a.endpoints,
                egress: a.egress,
                first_content_timeout_s: a.first_content_timeout_s,
                balance_alert: a.balance_alert == null ? null : Number(a.balance_alert),
                remark: a.remark,
              }
            : { egress: "direct", endpoints: {} }
        }
      >
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item name="provider" label={t("account.vendor")} style={{ flex: 1 }} rules={[{ required: true, message: t("account.chooseVendor") }]}>
            <Select
              disabled={!isNew}
              showSearch
              optionFilterProp="label"
              placeholder={t("account.chooseVendor")}
              onChange={pickProvider}
              options={providers.map((p) => ({ value: p.code, label: p.name }))}
            />
          </Form.Item>
          <Form.Item name="name" label={t("account.name")} style={{ flex: 1 }} rules={[{ required: true, whitespace: true, message: t("account.nameRequired") }]}>
            <Input maxLength={100} placeholder={t("account.nameExample")} />
          </Form.Item>
        </Space.Compact>
        {provider?.hint && <p className={styles.muted} style={{ marginTop: -8, marginBottom: 12 }}>{provider.hint}</p>}
        {provider && (
          <>
            {provider.formats.map((f, i) => (
              <Form.Item
                key={f}
                name={["endpoints", f]}
                label={t("account.endpointOf", { format: FORMAT[f] ?? f, note: i === 0 && provider.formats.length > 1 ? t("account.recommended") : "" })}
                extra={i === 0 && provider.formats.length > 1 ? t("account.endpointHint") : undefined}
                rules={[{ required: provider.needs_endpoint && i === 0, message: t("account.endpointRequired") }]}
              >
                <Input placeholder={provider.endpoints[f] || t("account.endpointExample")} />
              </Form.Item>
            ))}
            <Form.Item
              name="secret"
              label={t("common.key")}
              extra={t("account.keyEncrypted")}
              rules={[{ required: isNew && !provider.key_optional, message: t("account.keyRequired") }]}
            >
              <Input.Password autoComplete="new-password" placeholder={isNew ? t("account.keyPlaceholder") : t("account.keepSecret", { masked: a?.secret_masked ?? "" })} />
            </Form.Item>
          </>
        )}
        <Form.Item
          name="egress"
          label={t("account.egress")}
          extra={provider?.overseas ? t("account.egressHint") : undefined}
        >
          <Radio.Group>
            <Radio value="direct">{t("account.direct")}</Radio>
            <Radio value="proxy">{t("account.proxy")}</Radio>
          </Radio.Group>
        </Form.Item>
        <Space.Compact block style={{ gap: 12 }}>
          <Form.Item name="first_content_timeout_s" label={t("account.firstTokenTimeout")} style={{ flex: 1 }} extra={t("account.firstTokenHint")}>
            <InputNumber min={10} max={3600} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item
            name="balance_alert"
            label={t("account.balanceAlert")}
            style={{ flex: 1 }}
            extra={provider && !provider.can_balance ? t("account.balanceUnavailable") : t("account.balanceAlertHint")}
          >
            <InputNumber min={0} disabled={!!provider && !provider.can_balance} style={{ width: "100%" }} />
          </Form.Item>
        </Space.Compact>
        <Form.Item name="remark" label={t("common.remark")}>
          <Input.TextArea rows={2} maxLength={1000} placeholder={t("account.notesPlaceholder")} />
        </Form.Item>
        <Space align="start">
          <Form.Item name="upstream_model" style={{ marginBottom: 8 }}>
            <Input style={{ width: 240 }} placeholder={t("account.testModel")} />
          </Form.Item>
          <Button loading={testDraft.isPending || test.isPending} onClick={() => void runTest()}>
            {t("common.testConnection")}
          </Button>
        </Space>
      </Form>
      {probe && (probe.error ? <Alert type="error" showIcon message={probe.error} /> : probe.result ? <ProbeResult result={probe.result} /> : null)}
    </Modal>
  );
}
