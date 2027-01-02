"use client";

import { DataTable, type DataTableProps, Icon, ListToolbar, NameCell, PageHead, SearchInput } from "@atlas/ui";
import { Button, Tag } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useState } from "react";

import { useAgents } from "@/api/agents";
import { useWeakDescriptions } from "@/api/descriptions";
import { type GwService, useGwServices } from "@/api/mcp-gateway";
import { StepCards, Welcome } from "@/components/flow/Flow";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { askHref } from "@/lib/chat-draft";
import { McpGate } from "./McpGate";
import styles from "./mcp.module.css";
import { type ServiceStatus, statusOf } from "./status";
import { CONNECT_STEPS, ownersText, reachOfService, scopeText } from "./words";

export function ServicesPage() {
  return <McpGate>{(me) => (me.can_manage ? <ManagedServices /> : <UsableServices />)}</McpGate>;
}

const matches = (q: string) => (one: GwService) =>
  `${one.display_name}\n${one.name}\n${one.description}`.toLowerCase().includes(q.trim().toLowerCase());

const SERVICE_COLUMN = {
  title: t("mcp.service"),
  render: (_: unknown, { service }: { service: GwService }) => (
    <NameCell
      name={service.display_name}
      tags={service.platform && <Tag>{t("mcp.fromPlatform")}</Tag>}
      sub={<span className={styles.oneLine}>{service.description}</span>}
    />
  ),
};

interface ListProps<T extends { service: GwService }> {
  rows: T[];
  columns: DataTableProps<T>["columns"];
  q: string;
  onSearch: (q: string) => void;
  onOpen: (row: T) => void;
  extra?: ReactNode;
  services: ReturnType<typeof useGwServices>;
}

function ServiceList<T extends { service: GwService }>({ rows, columns, q, onSearch, onOpen, extra, services }: ListProps<T>) {
  return (
    <PageFrame
      head={
        <>
          <PageHead title={t("nav.services")} extra={extra} />
          <ListToolbar>
            <SearchInput value={q} onChange={onSearch} placeholder={t("mcp.searchServices")} />
          </ListToolbar>
        </>
      }
    >
      <DataTable<T>
        rowKey={(one) => one.service.name}
        dataSource={rows}
        loading={services.isPending}
        error={services.error}
        onRetry={() => void services.refetch()}
        empty={q ? t("agent.noMatch") : t("mcp.noneYet")}
        onOpen={onOpen}
        columns={columns}
      />
    </PageFrame>
  );
}

interface ManagedRow {
  service: GwService;
  status: ServiceStatus;
}

function ManagedServices() {
  const router = useRouter();
  const servicesQ = useGwServices();
  const weak = useWeakDescriptions(true).data?.services ?? {};
  const [q, setQ] = useState("");
  const connect = (
    <Link href="/mcp/connect">
      <Button type="primary" icon={<Icon name="plus" size={14} />}>
        {t("mcp.addService")}
      </Button>
    </Link>
  );

  if (servicesQ.data?.length === 0)
    return (
      <PageFrame head={<PageHead title={t("nav.services")} />}>
        <Welcome title={t("mcp.noneYet")}>
          <div>{t("mcp.whatIsService")}</div>
          <StepCards names={CONNECT_STEPS} />
          <div className={styles.welcomeActions}>{connect}</div>
        </Welcome>
      </PageFrame>
    );

  const rows = (servicesQ.data ?? [])
    .filter(matches(q))
    .map((service) => ({ service, status: statusOf(service, weak[service.name] ?? 0) }))
    .sort((a, b) => b.status.order - a.status.order);

  return (
    <ServiceList<ManagedRow>
      rows={rows}
      q={q}
      onSearch={setQ}
      services={servicesQ}
      extra={connect}
      onOpen={({ status }) => router.push(status.href)}
      columns={[
        SERVICE_COLUMN,
        {
          title: t("common.status"),
          width: 300,
          render: (_, { status }) => (
            <>
              <Tag color={status.tag.color}>{status.tag.label}</Tag>
              {status.text && (
                <div className={styles.now} data-warn={status.warn || undefined}>
                  {status.text}
                </div>
              )}
            </>
          ),
        },
        {
          title: t("scope.title"),
          width: 190,
          render: (_, { service }) => scopeText(reachOfService(service)) || <span className={styles.faint}>{t("scope.notSet")}</span>,
        },
        {
          title: "",
          width: 120,
          align: "right",
          render: (_, { status }) => (
            <Link href={status.href}>
              <Button size="small" type={status.order > 0 ? "primary" : "default"} ghost={status.order > 0}>
                {status.action}
              </Button>
            </Link>
          ),
        },
      ]}
    />
  );
}

interface UsableRow {
  service: GwService;
  agents: { id: string; name: string }[];
  usable: boolean;
}

function UsableServices() {
  const router = useRouter();
  const servicesQ = useGwServices();
  const agentsQ = useAgents({ status: "enabled" });
  const [q, setQ] = useState("");
  const rows: UsableRow[] = (servicesQ.data ?? [])
    .filter(matches(q))
    .map((service) => {
      const agents = (agentsQ.data?.data ?? []).filter((one) => service.agents.includes(one.id));
      return { service, agents, usable: !service.failing && (service.everyone || agents.length > 0) };
    })
    .sort((a, b) => Number(b.usable) - Number(a.usable));

  return (
    <ServiceList<UsableRow>
      rows={rows}
      q={q}
      onSearch={setQ}
      services={servicesQ}
      onOpen={({ service }) => router.push(`/mcp/services/${service.name}`)}
      columns={[
        SERVICE_COLUMN,
        {
          title: t("mcp.usableAgents"),
          width: 320,
          render: (_, { service, agents }) => {
            if (service.failing)
              return (
                <>
                  <Tag color="error">{t("mcp.failing")}</Tag>
                  <div className={styles.now}>{t("mcp.askOwners", { owners: ownersText(service) })}</div>
                </>
              );
            if (service.everyone) return t("mcp.allAgents");
            return agents.map((one) => one.name).join(t("common.listSeparator")) || <span className={styles.faint}>{t("mcp.noAgent")}</span>;
          },
        },
        {
          title: "",
          width: 120,
          align: "right",
          render: (_, { usable, agents, service }) =>
            usable && (
              <Link href={askHref(undefined, service.everyone ? undefined : agents[0]?.id)}>
                <Button size="small">{t("mcp.startChat")}</Button>
              </Link>
            ),
        },
      ]}
    />
  );
}
