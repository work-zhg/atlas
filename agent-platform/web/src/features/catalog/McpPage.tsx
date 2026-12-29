"use client";

import { CardGrid, CountFilter, EmptyState, ErrorBox, errorText, Icon, ItemCard, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { Alert, App as AntdApp, Button, Input, Modal, Radio, Segmented, Skeleton, Tag } from "antd";
import { useRouter } from "next/navigation";
import { type ReactNode, useMemo, useState } from "react";

import { t } from "@/i18n";
import {
  GW_KIND,
  type GwCredentialIn,
  type GwDiscovered,
  type GwKind,
  type GwMe,
  type GwService,
  type GwVisibility,
  useCreateGwService,
  useGwDiscover,
  useGwMe,
  useGwServices,
} from "@/api/mcp-gateway";
import { PageFrame } from "@/components/PageFrame";
import pageStyles from "@/features/agents/agents.module.css";
import styles from "./catalog.module.css";
import {
  type Connection,
  ConnectionFields,
  CredentialFields,
  DiscoverError,
  DiscoveredTable,
  FormField,
  IdentityCheckbox,
  connectionBody,
  credentialBody,
  defaultPicked,
  emptyConnection,
} from "./McpForms";

export function GwGate({ children }: { children: (me: GwMe) => ReactNode }) {
  const meQ = useGwMe();
  if (meQ.error) {
    return (
      <PageFrame>
        <Alert type="error" showIcon message={t("mcp.serviceDown")} description={errorText(meQ.error)} />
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

export function McpPage() {
  return <GwGate>{(me) => <ServicesList me={me} />}</GwGate>;
}

export function MyAccess({ s }: { s: GwService }) {
  if (s.my.owner) return <Tag color="gold">{t("mcp.managedByMe")}</Tag>;
  switch (s.my.scope) {
    case "public":
      return <Tag color="success">{t("mcp.usable")}</Tag>;
    case "all":
      return <Tag color="success">{t("mcp.usable")}</Tag>;
    case "tools":
      return <Tag color="success">{t("mcp.usableTools", { count: s.my.tools.length })}</Tag>;
    case "no_key":
      return <span className={styles.muted}>{t("mcp.requestKeyFirst")}</span>;
    default:
      return <span className={styles.muted}>{t("mcp.needsAuthorization")}</span>;
  }
}

const canUse = (s: GwService) => s.my.owner || ["public", "all", "tools"].includes(s.my.scope);

type Scope = "use" | "mine" | "all";

function ServicesList({ me }: { me: GwMe }) {
  const router = useRouter();
  const servicesQ = useGwServices();
  const [scope, setScope] = useState<Scope>("use");
  const [q, setQ] = useState("");
  const [registering, setRegistering] = useState(false);
  const services = servicesQ.data ?? [];
  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return services.filter(
      (s) =>
        (scope === "all" || (scope === "mine" ? s.my.owner : canUse(s))) &&
        (!needle || `${s.name} ${s.display_name} ${s.description}`.toLowerCase().includes(needle)),
    );
  }, [services, q, scope]);
  const href = (name: string) => `/mcp/services/${encodeURIComponent(name)}`;

  return (
    <PageFrame
      head={
        <>
          <PageHead
            title={t("nav.services")}
            extra={
              me.can_manage && (
                <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setRegistering(true)}>
                  {t("mcp.addService")}
                </Button>
              )
            }
          />
          <ListToolbar>
            <SearchInput value={q} onChange={setQ} placeholder={t("mcp.searchServices")} />
            <CountFilter<Scope>
              value={scope}
              onChange={setScope}
              options={[
                { value: "use", label: t("mcp.usableByMe"), count: services.filter(canUse).length },
                { value: "mine", label: t("mcp.managedByMe"), count: services.filter((s) => s.my.owner).length },
                ...(me.can_manage ? [{ value: "all" as const, label: t("common.all"), count: services.length }] : []),
              ]}
            />
          </ListToolbar>
        </>
      }
    >
      <ErrorBox error={servicesQ.error} onRetry={() => void servicesQ.refetch()} />
      {servicesQ.isPending ? (
        <Skeleton active paragraph={{ rows: 6 }} />
      ) : servicesQ.isLoadingError ? null : rows.length === 0 ? (
        <EmptyState>
          {q ? t("agent.noMatch") : scope === "mine" ? t("mcp.noneManaged") : t("mcp.noneUsable")}
        </EmptyState>
      ) : (
        <CardGrid>
          {rows.map((s) => (
            <ItemCard
              key={s.name}
              href={href(s.name)}
              icon={
                <span className={pageStyles.avatar} style={{ background: "#e0f2fe", color: "#0369a1" }}>
                  <Icon name="plug" size={18} />
                </span>
              }
              title={s.display_name}
              tags={
                <>
                  {s.visibility === "public" && <Tag>{t("gateway.public")}</Tag>}
                  {!s.enabled && <Tag>{t("common.disabled")}</Tag>}
                </>
              }
              sub={<span style={{ fontFamily: "var(--mono)" }}>{s.name}</span>}
              desc={s.description || t("common.noDescription")}
              foot={
                <>
                  {t("gateway.toolCount", { count: s.active_tool_count })}
                  {s.fetch_error && <Tag color="warning">{t("mcp.syncFailed")}</Tag>}
                </>
              }
              actions={<MyAccess s={s} />}
              muted={!s.enabled}
            />
          ))}
        </CardGrid>
      )}
      {registering && (
        <RegisterModal
          onClose={() => setRegistering(false)}
          onCreated={(name) => {
            setRegistering(false);
            router.push(href(name));
          }}
        />
      )}
    </PageFrame>
  );
}

const DISCOVER_LABEL: Record<GwKind, { button: string; hint: string; first: string }> = {
  mcp: { button: t("mcp.connectAndRead"), hint: t("mcp.connectAndReadHint"), first: t("mcp.connectFirst") },
  rest: { button: t("mcp.parseOpenapi"), hint: t("mcp.parseOpenapiHint"), first: t("mcp.parseFirst") },
  grpc: { button: t("mcp.discoverMethods"), hint: t("mcp.discoverMethodsHint"), first: t("mcp.discoverFirst") },
};

function RegisterModal({ onClose, onCreated }: { onClose: () => void; onCreated: (name: string) => void }) {
  const { message } = AntdApp.useApp();
  const create = useCreateGwService();
  const discover = useGwDiscover();
  const [kind, setKind] = useState<GwKind>("mcp");
  const [name, setName] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<GwVisibility>("private");
  const [connection, setConnectionRaw] = useState<Connection>(emptyConnection("mcp"));
  const [credential, setCredentialRaw] = useState<GwCredentialIn>({ type: "none" });
  const [descriptor, setDescriptorRaw] = useState<string | null>(null);
  const [passIdentity, setPassIdentity] = useState(true);
  const [found, setFound] = useState<GwDiscovered | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const manual = kind === "rest" && connection.source === "manual";

  const stale = () => {
    setFound(null);
    setPicked([]);
    discover.reset();
  };
  const setConnection = (c: Connection) => {
    setConnectionRaw(c);
    stale();
  };
  const setCredential = (c: GwCredentialIn) => {
    setCredentialRaw(c);
    stale();
  };
  const setDescriptor = (d: string | null) => {
    setDescriptorRaw(d);
    stale();
  };
  const switchKind = (k: GwKind) => {
    setKind(k);
    setConnectionRaw(emptyConnection(k));
    setCredentialRaw({ type: "none" });
    setDescriptorRaw(null);
    stale();
  };

  const body = () => ({
    kind,
    connection: connectionBody(kind, connection),
    credential: credentialBody(credential),
    descriptor: kind === "grpc" ? descriptor : null,
  });

  const runDiscover = () =>
    discover.mutate(body(), {
      onSuccess: (d) => {
        setFound(d);
        setPicked(defaultPicked(d));
      },
    });

  const submit = () => {
    if (!/^[a-z][a-z0-9-]{1,23}$/.test(name)) {
      message.error(t("mcp.serviceNameRule"));
      return;
    }
    if (!displayName.trim()) {
      message.error(t("mcp.nameRequired"));
      return;
    }
    if (!manual && !found) {
      message.error(DISCOVER_LABEL[kind].first);
      return;
    }
    if (kind !== "mcp" && !manual && picked.length === 0) {
      message.error(t("mcp.pickOne", { kind: kind === "rest" ? t("gateway.api") : t("gateway.method") }));
      return;
    }
    create.mutate(
      {
        ...body(),
        name,
        display_name: displayName.trim(),
        description: description.trim(),
        visibility,
        pass_identity: passIdentity,
        selected: kind === "mcp" || manual ? [] : picked,
      },
      {
        onSuccess: (d) => {
          message.success(t("mcp.connected", { name: d.display_name, count: d.tools.length }));
          onCreated(d.name);
        },
        onError: (e) => message.error(errorText(e)),
      },
    );
  };

  return (
    <Modal
      open
      width={880}
      title={t("mcp.addService")}
      okText={t("mcp.connect")}
      okButtonProps={{ loading: create.isPending }}
      onCancel={onClose}
      onOk={submit}
    >
      <div className={styles.secTitle}>{t("mcp.connectionType")}</div>
      <Segmented
        value={kind}
        onChange={(v) => switchKind(v as GwKind)}
        options={Object.entries(GW_KIND).map(([value, k]) => ({ value, label: k.label }))}
      />
      <div className={styles.muted} style={{ fontSize: 12, marginTop: 6 }}>
        {GW_KIND[kind].desc}
      </div>

      <div className={styles.secTitle}>{t("common.basicInfo")}</div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }}>
        <FormField label={t("mcp.serviceId")} hint={t("mcp.fixedAfterConnect")}>
          <Input value={name} onChange={(e) => setName(e.target.value.trim().toLowerCase())} placeholder={t("mcp.serviceIdHint")} />
        </FormField>
        <FormField label={t("common.name")}>
          <Input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={100} />
        </FormField>
      </div>
      <FormField label={t("common.description")}>
        <Input value={description} onChange={(e) => setDescription(e.target.value)} />
      </FormField>
      <FormField label={t("mcp.whoCanUse")}>
        <Radio.Group value={visibility} onChange={(e) => setVisibility(e.target.value)}>
          <Radio value="private">{t("mcp.authorizedOnly")}</Radio>
          <Radio value="public">{t("mcp.everyone")}</Radio>
        </Radio.Group>
      </FormField>

      <div className={styles.secTitle}>{t("mcp.connection")}</div>
      <ConnectionFields
        kind={kind}
        value={connection}
        onChange={setConnection}
        descriptor={{ value: descriptor, onChange: setDescriptor }}
      />

      <div className={styles.secTitle}>{t("mcp.authentication")}</div>
      <CredentialFields kind={kind} value={credential} onChange={setCredential} />
      <IdentityCheckbox kind={kind} value={passIdentity} onChange={setPassIdentity} />

      <div className={styles.secTitle}>{t("studio.tools")}</div>
      {manual ? (
        <div className={styles.muted}>{t("mcp.addApisLater")}</div>
      ) : (
        <>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
            <Button size="small" loading={discover.isPending} onClick={runDiscover}>
              {DISCOVER_LABEL[kind].button}
            </Button>
            <span className={styles.muted} style={{ fontSize: 12 }}>
              {DISCOVER_LABEL[kind].hint}
            </span>
          </div>
          <DiscoverError error={discover.error} />
          {found && <DiscoveredTable found={found} picked={picked} onPick={setPicked} />}
        </>
      )}
    </Modal>
  );
}
