"use client";

import { ErrorBox, errorText, Icon, PageHead, PersonAvatar } from "@atlas/ui";
import { App as AntdApp, Button, Skeleton, Tabs, Tag } from "antd";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { useAgents } from "@/api/agents";
import { type GwScope, type GwServiceDetail, useGwScope, useGwService, useScopeActions, useServiceActions } from "@/api/mcp-gateway";
import { Block, Heading, Notice } from "@/components/flow/Flow";
import { PageFrame } from "@/components/PageFrame";
import { t } from "@/i18n";
import { askHref } from "@/lib/chat-draft";
import { toMinute } from "@/lib/time";
import { AddOwner } from "./AddMembers";
import { ConnectionTab, CredentialModal } from "./ConnectionTab";
import { DescriptionStrip } from "./DescriptionStrip";
import { EditServiceModal } from "./EditServiceModal";
import styles from "./mcp.module.css";
import { ScopeBox } from "./ScopeBox";
import { newsText, tagOf } from "./status";
import { type Show, ToolTable } from "./ToolTable";
import { ownersText, reachOfService, scopeText } from "./words";

type Tab = "tools" | "scope" | "connection";

export function ServicePage({ name }: { name: string }) {
  const router = useRouter();
  const serviceQ = useGwService(name);
  const service = serviceQ.data;
  const draft = service?.status === "draft";

  useEffect(() => {
    if (draft) router.replace(`/mcp/connect/${name}`);
  }, [draft, router, name]);

  if (!service || draft)
    return (
      <PageFrame>
        {serviceQ.error ? <ErrorBox error={serviceQ.error} onRetry={() => void serviceQ.refetch()} /> : <Skeleton active />}
      </PageFrame>
    );
  return service.manage ? <Managed service={service} /> : <Usable service={service} />;
}

function Head({ service, actions }: { service: GwServiceDetail; actions?: ReactNode }) {
  const tag = tagOf(service);
  return (
    <PageHead
      back="/mcp"
      title={service.display_name}
      tags={
        <>
          <Tag color={tag.color}>{tag.label}</Tag>
          {service.platform && <Tag>{t("mcp.fromPlatform")}</Tag>}
        </>
      }
      sub={service.description}
      extra={actions}
    />
  );
}

function Managed({ service }: { service: GwServiceDetail }) {
  const router = useRouter();
  const { modal, message } = AntdApp.useApp();
  const { enable, disable } = useServiceActions(service.name);
  const scopeQ = useGwScope(service.name);
  const [editing, setEditing] = useState(false);
  const [show, setShow] = useState<Show>("all");
  const tab = (useSearchParams().get("tab") ?? "tools") as Tab;
  const turnTo = (to: Tab) => router.replace(`/mcp/services/${service.name}?tab=${to}`);
  const failed = (e: Error) => void message.error(errorText(e));
  const turnOn = () => enable.mutate(undefined, { onSuccess: () => message.success(t("common.enabled")), onError: failed });
  const askOff = () =>
    modal.confirm({
      title: t("service.disableTitle", { name: service.display_name }),
      content: t("mcp.disableWarning", { scope: scopeText(reachOfService(service)) || t("mcp.inScope") }),
      okText: t("common.disable"),
      okButtonProps: { danger: true },
      onOk: () => disable.mutateAsync().then(() => void message.success(t("common.disabled")), failed),
    });

  return (
    <PageFrame
      head={
        <Head
          service={service}
          actions={
            service.can_manage && (
              <>
                {service.status === "enabled" && <Button onClick={askOff}>{t("common.disable")}</Button>}
                <Button onClick={() => setEditing(true)}>{t("common.edit")}</Button>
              </>
            )
          }
        />
      }
    >
      <Tabs
        activeKey={tab}
        onChange={(to) => turnTo(to as Tab)}
        items={[
          { key: "tools", label: t("studio.tools") },
          { key: "scope", label: t("scope.title") },
          { key: "connection", label: t("mcp.connection") },
        ]}
      />
      <Banner
        service={service}
        enabling={enable.isPending}
        onEnable={turnOn}
        onScope={tab === "scope" ? undefined : () => turnTo("scope")}
        onNew={
          tab === "tools" && show === "added"
            ? undefined
            : () => {
                setShow("added");
                turnTo("tools");
              }
        }
      />
      {tab === "tools" && (
        <>
          {service.can_manage && service.status === "enabled" && <DescriptionStrip service={service} />}
          <ToolTable service={service} show={show} onShow={setShow} />
        </>
      )}
      {tab === "scope" && (
        <>
          <ErrorBox error={scopeQ.error} onRetry={() => void scopeQ.refetch()} />
          {scopeQ.isPending && <Skeleton active />}
          {scopeQ.data && (
            <>
              <ScopeBox service={service} scope={scopeQ.data} />
              <Owners service={service} scope={scopeQ.data} />
            </>
          )}
        </>
      )}
      {tab === "connection" && <ConnectionTab service={service} />}
      {editing && <EditServiceModal service={service} onClose={() => setEditing(false)} />}
    </PageFrame>
  );
}

interface BannerProps {
  service: GwServiceDetail;
  enabling: boolean;
  onEnable: () => void;
  onScope?: () => void;
  onNew?: () => void;
}

function Banner({ service, enabling, onEnable, onScope, onNew }: BannerProps) {
  const { message } = AntdApp.useApp();
  const { acknowledge } = useServiceActions(service.name);
  const [swapping, setSwapping] = useState(false);
  const affected = useAgents({ status: "enabled" }).data?.data.filter((one) => service.agents.includes(one.id)) ?? [];
  const { failing, manage, can_manage } = service;
  const news = manage?.news;
  const said = news ? newsText(news) : "";

  if (service.status === "disabled")
    return (
      <Notice
        tone="plain"
        title={t("mcp.isOff")}
        action={
          can_manage && (
            <Button type="primary" ghost loading={enabling} onClick={onEnable}>
              {t("common.enable")}
            </Button>
          )
        }
      >
        {t("mcp.isOffNote")}
      </Notice>
    );
  if (failing) {
    const rejected = failing.problem === "credential_rejected" || failing.problem === "login_required";
    return (
      <>
        <Notice
          tone="stop"
          title={t("mcp.failingSince", { reason: failing.text, time: toMinute(failing.since) })}
          action={
            can_manage &&
            (rejected ? (
              <Button type="primary" ghost onClick={() => setSwapping(true)}>
                {t("mcp.replaceCredential")}
              </Button>
            ) : (
              <Link href={`/mcp/services/${service.name}?tab=connection`}>
                <Button>{t("mcp.viewConnection")}</Button>
              </Link>
            ))
          }
        >
          {service.everyone
            ? t("mcp.affectsEveryone")
            : affected.length > 0 && t("mcp.affectedAgents", { agents: affected.map((one) => one.name).join(t("common.listSeparator")) })}
        </Notice>
        {swapping && <CredentialModal service={service} onClose={() => setSwapping(false)} />}
      </>
    );
  }
  if (said && can_manage)
    return (
      <Notice
        tone="warn"
        title={said}
        action={
          <>
            {!!news?.added && onNew && <Button onClick={onNew}>{t("common.view")}</Button>}
            <Button
              type="primary"
              ghost
              loading={acknowledge.isPending}
              onClick={() => acknowledge.mutate(undefined, { onError: (e) => void message.error(errorText(e)) })}
            >
              {t("mcp.gotIt")}
            </Button>
          </>
        }
      >
        <NewsDetail service={service} />
      </Notice>
    );
  if (!scopeText(reachOfService(service)))
    return (
      <Notice
        tone="warn"
        title={t("mcp.nobodyCanUse")}
        action={
          onScope && (
            <Button type="primary" ghost onClick={onScope}>
              {t("mcp.setUp")}
            </Button>
          )
        }
      />
    );
  return null;
}

function NewsDetail({ service }: { service: GwServiceDetail }) {
  const named = (names: string[]) => names.join(t("common.listSeparator"));
  const off = service.tools.filter((one) => one.news === "added" && one.status !== "active").map((one) => one.name);
  const stopped = service.tools.filter((one) => one.news === "stopped").map((one) => one.name);
  return (
    <>
      {stopped.length > 0 && <div>{t("mcp.stoppedTools", { tools: named(stopped) })}</div>}
      {off.length > 0 && <div>{t("mcp.addedOffTools", { tools: named(off) })}</div>}
      {service.removed_tools.length > 0 && <div>{t("mcp.removedTools", { tools: named(service.removed_tools) })}</div>}
    </>
  );
}

function Owners({ service, scope }: { service: GwServiceDetail; scope: GwScope }) {
  const { modal, message } = AntdApp.useApp();
  const { addOwner, removeOwner } = useScopeActions(service.name);
  const [adding, setAdding] = useState(false);
  const { owners, can_edit } = scope;
  const askRemove = (id: string, name: string) =>
    modal.confirm({
      title: t("scope.removeMember", { name }),
      content: t("scope.removeOwnerNote", { name }),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      onOk: () => removeOwner.mutateAsync(id).catch((e: Error) => void message.error(errorText(e))),
    });
  return (
    <Block>
      <div className={styles.groupHead}>
        <div>
          <b>{t("scope.owners")}</b>
          <div className={styles.hint}>{t("scope.ownersHint")}</div>
        </div>
        {can_edit && (
          <Button icon={<Icon name="plus" size={14} />} onClick={() => setAdding(true)}>
            {t("common.add")}
          </Button>
        )}
      </div>
      <ul className={styles.members}>
        {owners.map((one) => (
          <li key={one.user_id}>
            <PersonAvatar name={one.name} />
            <b>{one.name}</b>
            {can_edit && owners.length > 1 && (
              <Button
                type="text"
                size="small"
                aria-label={t("scope.removeMember", { name: one.name })}
                icon={<Icon name="x" size={14} />}
                onClick={() => askRemove(one.user_id, one.name)}
              />
            )}
          </li>
        ))}
      </ul>
      {adding && (
        <AddOwner had={owners.map((one) => one.user_id)} onAdd={(id) => addOwner.mutateAsync(id)} onClose={() => setAdding(false)} />
      )}
    </Block>
  );
}

function Usable({ service }: { service: GwServiceDetail }) {
  const [show, setShow] = useState<Show>("all");
  const agents = (useAgents({ status: "enabled" }).data?.data ?? []).filter((one) => service.agents.includes(one.id));
  const inChat = service.everyone || agents.length > 0;
  const byKey = service.my.scope !== "none";
  const names = agents.map((one) => one.name).join(t("common.listSeparator"));
  const chatNote = () => {
    if (service.failing) return t("mcp.failingAskOwners", { owners: ownersText(service) });
    if (service.everyone) return t("mcp.askAnyAgent");
    return inChat ? t("mcp.askTheseAgents", { agents: names }) : t("mcp.noAgentCanUse");
  };
  return (
    <PageFrame head={<Head service={service} />}>
      <Block>
        <div className={styles.groupHead}>
          <div>
            <b>{t("mcp.useInChat")}</b>
            <div className={styles.hint}>{chatNote()}</div>
          </div>
          {inChat && !service.failing && (
            <Link href={askHref(undefined, service.everyone ? undefined : agents[0]?.id)}>
              <Button type="primary">{t("mcp.startChat")}</Button>
            </Link>
          )}
        </div>
      </Block>
      <Block>
        <div className={styles.groupHead}>
          <div>
            <b>{t("mcp.useInTools")}</b>
            <div className={styles.hint}>{byKey ? t("mcp.needsKey") : t("mcp.notGranted", { owners: ownersText(service) })}</div>
          </div>
          {byKey && (
            <Link href="/mcp/keys">
              <Button>{t("mcp.viewSetup")}</Button>
            </Link>
          )}
        </div>
      </Block>
      <Heading>{t("studio.tools")}</Heading>
      <ToolTable service={service} show={show} onShow={setShow} />
    </PageFrame>
  );
}
