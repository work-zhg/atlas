"use client";

import { CountFilter, DataTable, errorText, Icon, ListToolbar, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { Alert, App as AntdApp, Button, Drawer, Segmented, Skeleton, Tabs, Tag } from "antd";
import { THINKING_LABEL } from "@atlas/model-params-ui";
import Link from "next/link";
import { type ComponentProps, type ReactNode, useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  interfacesText,
  MG_ADOPTION_SOURCE,
  MG_HEALTH,
  MG_MODEL_STATUS,
  type MgMe,
  type MgModel,
  marketLimitText,
  useMgMarketActions,
  useMgMe,
  useMgModelActions,
  useMgModels,
} from "@/api/model-gateway";
import { PageFrame } from "@/components/PageFrame";
import styles from "@/features/catalog/catalog.module.css";
import { GrantsModal, ModelFormModal } from "./ModelForms";
import { FORMAT_HINT, fmtTokens, grantLabel, priceText, snippet, type SnippetKind } from "./shared";

export function MgGate({ children }: { children: (me: MgMe) => ReactNode }) {
  const meQ = useMgMe();
  if (meQ.error) {
    return (
      <PageFrame>
        <Alert type="error" showIcon message={t("model.serviceDown")} description={errorText(meQ.error)} />
      </PageFrame>
    );
  }
  if (!meQ.data) {
    return (
      <PageFrame>
        <Skeleton active paragraph={{ rows: 6 }} />
      </PageFrame>
    );
  }
  return <>{children(meQ.data)}</>;
}

export function ModelsPage() {
  return <MgGate>{(me) => <ModelsList manage={me.can_manage} gatewayUrl={me.gateway_url} />}</MgGate>;
}

type RowActionItem = ComponentProps<typeof RowActions>["items"][number];
type Filter = "all" | "public" | "private" | "off";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: t("common.all") },
  { value: "public", label: t("key.public") },
  { value: "private", label: t("key.private") },
  { value: "off", label: t("common.disabled") },
];

function matches(m: MgModel, filter: Filter): boolean {
  if (filter === "all") return true;
  return filter === "off" ? !m.enabled : m.enabled && m.visibility === filter;
}

function ModelsList({ manage, gatewayUrl }: { manage: boolean; gatewayUrl: string | null }) {
  const { modal, message } = AntdApp.useApp();
  const modelsQ = useMgModels();
  const { toggle, remove } = useMgModelActions();
  const market = useMgMarketActions();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [detail, setDetail] = useState<string>();
  const [form, setForm] = useState<{ model?: MgModel }>();
  const [granting, setGranting] = useState<string>();

  const models = useMemo(() => modelsQ.data ?? [], [modelsQ.data]);
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return models.filter(
      (m) =>
        (!needle || m.name.toLowerCase().includes(needle) || m.display_name.toLowerCase().includes(needle)) &&
        matches(m, filter),
    );
  }, [models, q, filter]);
  const issues = manage ? models.filter((m) => m.enabled && (m.status === "degraded" || m.status === "unavailable")) : [];
  const current = models.find((m) => m.id === detail);
  const grantModel = models.find((m) => m.id === granting);

  const confirmDelete = (m: MgModel) =>
    modal.confirm({
      title: t("model.confirmDelete", { name: m.name }),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      content: t("model.deleteWarning", { name: m.name, keys: m.keys ? t("model.keysDrop", { count: m.keys }) : t("model.noKeysUsing") }),
      onOk: () =>
        remove.mutateAsync(m.id).then(
          (r) => {
            message.success(t("model.deletedNamed", { name: m.name, note: r.keys_updated ? t("model.keysUpdated", { count: r.keys_updated }) : "" }));
            setDetail(undefined);
          },
          (e: Error) => message.error(errorText(e)),
        ),
    });
  const setEnabled = (m: MgModel, enabled: boolean) =>
    toggle.mutate(
      { id: m.id, enabled },
      { onSuccess: () => message.success(enabled ? t("common.enabled") : t("common.disabled")), onError: (e) => message.error(errorText(e)) },
    );

  const removeFromTenant = (m: MgModel, adoption: string) =>
    modal.confirm({
      title: t("model.confirmRemove", { name: m.display_name }),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      content: t("model.removeWarning", { keys: m.keys ? t("model.keysStop", { count: m.keys }) : t("model.noKeysUsing") }),
      onOk: () =>
        market.remove.mutateAsync(adoption).then(
          () => {
            message.success(t("model.removedNamed", { name: m.display_name }));
            setDetail(undefined);
          },
          (e: Error) => message.error(errorText(e)),
        ),
    });

  const marketOps = (m: MgModel, { adoption_id: id, adoption_enabled: enabled }: NonNullable<MgModel["market"]>): RowActionItem[] => {
    const done = (text: string) => ({ onSuccess: () => message.success(text), onError: (e: Error) => message.error(errorText(e)) });
    const open = m.visibility === "public";
    return [
      !open && { key: "grant", label: t("model.giveAccess"), primary: true, onClick: () => setGranting(m.id) },
      {
        key: "visibility",
        label: open ? t("model.makePrivate") : t("model.makePublic"),
        primary: true,
        onClick: () =>
          market.update.mutate({ id, visibility: open ? "private" : "public" }, done(open ? t("model.madePrivate") : t("model.madePublic"))),
      },
      {
        key: "enabled",
        label: enabled ? t("model.disableInOrg") : t("common.enable"),
        danger: enabled,
        onClick: () => market.update.mutate({ id, enabled: !enabled }, done(enabled ? t("model.disabledInOrg") : t("common.enabled"))),
      },
      { key: "remove", label: t("common.remove"), danger: true, onClick: () => removeFromTenant(m, id) },
    ];
  };

  const ops = (m: MgModel): RowActionItem[] =>
    m.market
      ? marketOps(m, m.market)
      : [
          { key: "edit", label: t("common.edit"), primary: true, onClick: () => setForm({ model: m }) },
          m.visibility === "private" && { key: "grant", label: t("model.giveAccess"), primary: true, onClick: () => setGranting(m.id) },
          { key: "enabled", label: m.enabled ? t("common.disable") : t("common.enable"), danger: m.enabled, onClick: () => setEnabled(m, !m.enabled) },
          { key: "delete", label: t("common.delete"), danger: true, onClick: () => confirmDelete(m) },
        ];

  return (
    <PageFrame
      head={
        <>
          <PageHead
            title={t("common.models")}
            extra={
              manage && (
                <>
                  <Link href="/models/market">
                    <Button icon={<Icon name="grid" size={14} />}>{t("nav.modelMarket")}</Button>
                  </Link>
                  <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setForm({})}>
                    {t("model.register")}
                  </Button>
                </>
              )
            }
          />
          <ListToolbar>
            <SearchInput placeholder={t("model.search")} value={q} onChange={setQ} />
            {manage && (
              <CountFilter
                value={filter}
                onChange={setFilter}
                options={FILTERS.map((f) => ({ ...f, count: models.filter((m) => matches(m, f.value)).length }))}
              />
            )}
          </ListToolbar>
        </>
      }
    >
      {issues.length > 0 && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={clauses(issues.map((m) => t("model.nameWithHint", { name: m.display_name, hint: MG_MODEL_STATUS[m.status].hint })))}
        />
      )}
      <DataTable<MgModel>
        rowKey="id"
        loading={modelsQ.isPending}
        error={modelsQ.error}
        onRetry={() => void modelsQ.refetch()}
        dataSource={rows}
        empty={
          q || filter !== "all"
            ? t("model.noMatch")
            : manage
              ? t("model.emptyAdmin")
              : t("model.empty")
        }
        onOpen={(m) => setDetail(m.id)}
        columns={[
          { title: t("common.model"), render: (_, m) => <ModelName model={m} /> },
          ...(manage ? [{ title: t("account.routes"), width: 200, render: (_: unknown, m: MgModel) => <RouteChips model={m} /> }] : []),
          { title: t("context.title"), width: 90, render: (_, m) => fmtTokens(m.caps.context_window) },
          { title: t("model.priceColumn"), width: 230, render: (_, m) => priceText(m.price) },
          {
            title: t("mcp.whoCanUse"),
            width: 200,
            render: (_: unknown, m: MgModel) => (manage ? <AccessCell model={m} /> : m.access === "public" ? t("mcp.everyone") : t("model.sharedWithYou")),
          },
          ...(manage ? [{ title: t("common.status"), width: 120, render: (_: unknown, m: MgModel) => <StatusTag model={m} /> }] : []),
        ]}
      />

      <Drawer
        open={!!current}
        width={640}
        onClose={() => setDetail(undefined)}
        title={current ? <DrawerTitle model={current} /> : null}
        extra={current && manage ? <RowActions items={ops(current)} /> : null}
      >
        {current && <ModelDetail model={current} manage={manage} gatewayUrl={gatewayUrl} />}
      </Drawer>
      {form && <ModelFormModal model={form.model} models={models} onClose={() => setForm(undefined)} />}
      {grantModel && <GrantsModal model={grantModel} onClose={() => setGranting(undefined)} />}
    </PageFrame>
  );
}

function ModelName({ model: m }: { model: MgModel }) {
  return (
    <div>
      <b>{m.display_name}</b> {!m.caps.interfaces.includes("chat") && <Tag>{interfacesText(m.caps)}</Tag>}
      {m.caps.vision && <Tag color="blue">{t("model.vision")}</Tag>}
      {m.source === "market" && <Tag color="purple">{t("nav.modelMarket")}</Tag>}
      <div className={styles.desc2} style={{ fontFamily: "var(--mono)" }}>
        {m.name}
      </div>
    </div>
  );
}

function RouteChips({ model: m }: { model: MgModel }) {
  if (m.source === "market") return <span className={styles.muted}>{t("model.byPlatform")}</span>;
  if (!m.routes.length) return <span className={styles.muted}>—</span>;
  const accounts = [...new Map(m.routes.map((r) => [r.account_id, r])).values()];
  return (
    <span>
      {accounts.map((r) => (
        <Tag key={r.account_id} color={r.status === "ok" ? undefined : MG_HEALTH[r.status].color} title={MG_HEALTH[r.status].label}>
          {r.account_name}
        </Tag>
      ))}
    </span>
  );
}

function StatusTag({ model: m }: { model: MgModel }) {
  const mk = m.market;
  if (mk) {
    if (mk.market_status === "disabled") return <Tag color="error" title={t("model.platformDisabledHint")}>{t("model.platformDisabled")}</Tag>;
    if (!mk.adoption_enabled) return <Tag>{t("model.orgDisabled")}</Tag>;
    if (mk.market_status === "delisted")
      return (
        <Tag color="warning" title={mk.delist_reason || t("model.marketDelistedHint")}>
          {t("model.marketDelisted")}
        </Tag>
      );
  }
  const s = MG_MODEL_STATUS[m.status];
  return (
    <Tag color={s.color} title={s.hint || undefined}>
      {s.label}
    </Tag>
  );
}

function AccessCell({ model: m }: { model: MgModel }) {
  if (m.visibility === "public") return <span>{t("mcp.everyone")}</span>;
  const grants = m.grants ?? [];
  if (!grants.length)
    return (
      <Tag color="warning" title={t("model.adminsOnly")}>
        {t("model.privateNoAccess")}
      </Tag>
    );
  const labels = grants.map(grantLabel);
  return (
    <span>
      <Tag>{t("key.private")}</Tag>
      {labels.slice(0, 2).join(t("common.listSeparator"))}
      {labels.length > 2 && <span className={styles.muted}> {t("model.andMore", { count: labels.length })}</span>}
    </span>
  );
}

function DrawerTitle({ model: m }: { model: MgModel }) {
  return (
    <div>
      <div>
        {m.display_name} {m.visibility === "public" ? <Tag color="blue">{t("key.public")}</Tag> : <Tag>{t("key.private")}</Tag>}
        <StatusTag model={m} />
      </div>
      <div className={styles.sub} style={{ fontFamily: "var(--mono)", fontWeight: 400 }}>
        {m.name}
      </div>
    </div>
  );
}

function ModelDetail({ model: m, manage, gatewayUrl }: { model: MgModel; manage: boolean; gatewayUrl: string | null }) {
  const items = [
    ...(m.market
      ? [{ key: "market", label: t("common.source"), children: <MarketTab model={m} /> }]
      : manage
        ? [{ key: "routes", label: t("model.routesCount", { count: m.routes.length }), children: <RoutesTab model={m} /> }]
        : []),
    { key: "access", label: t("mcp.whoCanUse"), children: <AccessTab model={m} manage={manage} /> },
    { key: "spec", label: t("model.specAndPrice"), children: <SpecTab model={m} /> },
    { key: "code", label: t("model.sampleCode"), children: <CodeTab model={m} gatewayUrl={gatewayUrl} /> },
  ];
  return (
    <>
      {m.description && <p style={{ marginBottom: 8 }}>{m.description}</p>}
      {!m.enabled && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("model.disabledNote")}
        />
      )}
      <Tabs items={items} />
    </>
  );
}

function MarketTab({ model: m }: { model: MgModel }) {
  const mk = m.market!;
  return (
    <>
      {mk.market_status === "delisted" && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("model.delistedNote", { reason: mk.delist_reason ? t("model.reason", { reason: mk.delist_reason }) : "" })}
        />
      )}
      <Kv k={t("common.source")} v={t("model.fromMarket", { source: MG_ADOPTION_SOURCE[mk.adoption_source] ?? mk.adoption_source })} />
      <Kv k={t("model.orgLimit")} v={t("model.orgLimitNote", { limit: marketLimitText({ rpm: mk.rpm, concurrency: mk.concurrency }) })} />
      <Kv k={t("model.upstream")} v={t("model.upstreamByPlatform")} />
    </>
  );
}

function RoutesTab({ model: m }: { model: MgModel }) {
  const firstPriority = Math.min(...m.routes.map((r) => r.priority));
  return (
    <>
      <p className={styles.muted} style={{ marginBottom: 8 }}>
        {t("model.routesNote")}
      </p>
      <DataTable
        inset
        rowKey="id"
        dataSource={m.routes}
        columns={[
          {
            title: t("model.priority"),
            width: 80,
            render: (_, r) => (
              <span>
                {r.priority} <span className={styles.muted}>{r.priority === firstPriority ? t("model.preferred") : t("model.backup")}</span>
              </span>
            ),
          },
          { title: t("common.account"), render: (_, r) => r.account_name },
          {
            title: t("model.upstreamModel"),
            render: (_, r) => (
              <span style={{ fontFamily: "var(--mono)" }}>
                {r.upstream_model}
                {r.upstream_model !== m.name && (
                  <Tag style={{ marginLeft: 6 }} title={t("model.differentNameHint")}>
                    {t("model.differentName")}
                  </Tag>
                )}
              </span>
            ),
          },
          { title: t("model.weight"), width: 60, render: (_, r) => r.weight },
          { title: t("common.status"), width: 90, render: (_, r) => <Tag color={MG_HEALTH[r.status].color}>{MG_HEALTH[r.status].label}</Tag> },
        ]}
      />
    </>
  );
}

function AccessTab({ model: m, manage }: { model: MgModel; manage: boolean }) {
  if (m.visibility === "public") return <p>{t("model.publicNote")}</p>;
  if (!manage) return <p>{t("model.sharedNote")}</p>;
  const grants = m.grants ?? [];
  return grants.length ? (
    <div>
      {grants.map((g) => (
        <Tag key={g.id}>{grantLabel(g)}</Tag>
      ))}
      <p className={styles.muted} style={{ marginTop: 8 }}>
        {t("model.keysUsing", { count: m.keys })}
      </p>
    </div>
  ) : (
    <p className={styles.muted}>{t("model.noAccessGiven")}</p>
  );
}

function SpecTab({ model: m }: { model: MgModel }) {
  const c = m.caps;
  const chat = c.interfaces.includes("chat");
  return (
    <>
      <Kv k={t("model.interfaces")} v={interfacesText(c)} />
      <Kv k={t("model.contextWindowShort")} v={fmtTokens(c.context_window)} />
      <Kv k={t("model.maxOutputShort")} v={fmtTokens(c.max_output)} />
      {chat && (
        <>
          <Kv k={t("model.vision")} v={c.vision ? t("model.computerUse") : t("common.unsupported")} />
          <Kv k={t("model.toolCalling")} v={c.tools ? t("model.supported") : t("common.unsupported")} />
          <Kv k={t("model.thinking")} v={THINKING_LABEL[c.thinking]} />
          <Kv
            k={t("model.registeredParams")}
            v={
              c.params.length
                ? c.params.map((p) => (
                    <Tag key={p.key}>
                      {p.label || p.key}
                      {p.default !== undefined && p.default !== null ? t("model.paramDefault", { value: String(p.default) }) : ""}
                    </Tag>
                  ))
                : t("model.noParams")
            }
          />
        </>
      )}
      <Kv k={t("model.price")} v={t("model.priceUnit", { price: priceText(m.price) })} />
      <p className={styles.muted} style={{ marginTop: 8 }}>
        {t("model.capsNote")}
      </p>
    </>
  );
}

function CodeTab({ model: m, gatewayUrl }: { model: MgModel; gatewayUrl: string | null }) {
  const [kind, setKind] = useState<SnippetKind>(m.caps.interfaces.includes("chat") ? "claude-code" : "openai");
  return (
    <>
      <Segmented
        value={kind}
        onChange={(v) => setKind(v as typeof kind)}
        style={{ marginBottom: 8 }}
        options={[
          { value: "claude-code", label: "Claude Code" },
          { value: "universal", label: t("key.universalApi") },
          { value: "anthropic", label: t("format.anthropic") },
          { value: "openai", label: t("format.openai") },
        ]}
      />
      <pre className={styles.code}>{snippet(kind, gatewayUrl, m.name)}</pre>
      <p className={styles.muted} style={{ marginTop: 8 }}>
        {t("model.sampleNote", { hint: FORMAT_HINT })}
      </p>
    </>
  );
}

export function Kv({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className={styles.kv}>
      <span>{k}</span>
      <span>{v}</span>
    </div>
  );
}
